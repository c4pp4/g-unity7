"""Unit tests of scripts/lp.py and scripts/approve.py, without network. dpkg
compares the versions, so run them on Ubuntu or Debian:

  python3 -m unittest discover -s tests/scripts -v
"""

import argparse
import hashlib
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
import urllib.error
import zipfile
from unittest import mock

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")
sys.path.insert(0, os.path.join(ROOT, "scripts"))
os.environ.setdefault("GITHUB_REPOSITORY", "c4pp4/g-unity7")

import approve  # noqa: E402
import lp  # noqa: E402

CHANGELOG = """\
unity (7.7.1-0ubuntu4+gu7.2~26.10) stonking; urgency=medium

  * G Unity⁷ patches from c4pp4/gentoo-unity7@611f038323f8,
    built from c4pp4/g-unity7@2b3f6f9aaaaa.
  * Patches:
    - one.patch [0123456789ab]
    - ebuild-edits.patch [ba9876543210]
  * G-Unity7-Fingerprint: 0f0f0f0f0f0f0f0f0f0f0f0f0f0f0f0f
  * G-Unity7-Input: 1e1e1e1e1e1e1e1e1e1e1e1e1e1e1e1e

 -- c4pp4 <c4pp4@example.org>  Tue, 17 Nov 2026 22:00:00 +0100

unity (7.7.1-0ubuntu4) stonking-security; urgency=medium

  * SECURITY UPDATE: a problem
    - debian/patches/CVE-2026-1234.patch: fix it
    - CVE-2026-1234

 -- Security <security@example.org>  Mon, 16 Nov 2026 10:00:00 +0000

unity (7.7.1-0ubuntu3) stonking; urgency=medium

  * A fix without a CVE.

 -- Someone <someone@example.org>  Sun, 15 Nov 2026 10:00:00 +0000

unity (7.7.1-0ubuntu2) stonking; urgency=medium

  * Fixes for mfsa2026-01, also known as an older advisory.

 -- Someone <someone@example.org>  Sat, 14 Nov 2026 10:00:00 +0000
"""


class ParseChangelog(unittest.TestCase):
    def test_g_unity7_data(self):
        data = lp.parse_changelog(CHANGELOG)
        self.assertEqual(data["patches"], {"one.patch": "0123456789ab",
                                           "ebuild-edits.patch": "ba9876543210"})
        self.assertEqual(data["fingerprint"], "0f0f0f0f0f0f0f0f0f0f0f0f0f0f0f0f")
        self.assertEqual(data["input"], "1e1e1e1e1e1e1e1e1e1e1e1e1e1e1e1e")

    def test_upstream_entries(self):
        data = lp.parse_changelog(CHANGELOG)
        self.assertEqual(data["upstream"], [["7.7.1-0ubuntu4", True], ["7.7.1-0ubuntu3", False],
                                            ["7.7.1-0ubuntu2", True]])

    def test_only_the_first_entry(self):
        ours, ubuntu = CHANGELOG.split("\n\nunity (7.7.1-0ubuntu4) ", 1)
        data = lp.parse_changelog("unity (7.7.1-0ubuntu4) " + ubuntu + "\n\n" + ours)
        self.assertNotIn("fingerprint", data)
        self.assertEqual(data["patches"], {})


class Fetch(unittest.TestCase):
    def test_invalid_json_is_fetched_again(self):
        with mock.patch.object(lp, "fetch", side_effect=[b"{", b'{"a": 1}']), \
                mock.patch.object(lp.time, "sleep"):
            self.assertEqual(lp.get("https://example.org/a"), {"a": 1})


class PpaDebian(unittest.TestCase):
    """lp.py ppa-debian unpacks the debian/ of a version in a PPA, which the
    review compares with that of a new build: only the debian tarball, or the
    whole source up to a size."""
    PPA = "c4pp4/g-unity7-staging"

    @staticmethod
    def dsc(*files):
        lines = "".join(f" {hashlib.sha256(body).hexdigest() if body else '0' * 64} {size} {name}\n"
                        for name, size, body in files)
        return f"Format: 3.0 (quilt)\nSource: zim\nChecksums-Sha256:\n{lines}Files:\n d41d8 1 x\n".encode()

    @staticmethod
    def debian_tar(**members):
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w:xz") as tar:
            for name, text in members.items():
                data = text.encode()
                info = tarfile.TarInfo(f"debian/{name}")
                info.size = len(data)
                tar.addfile(info, io.BytesIO(data))
        return buf.getvalue()

    def run_debian(self, dsc, bodies, **kwargs):
        fetched = []

        def fetch(request):
            name = request.full_url.rsplit("/", 1)[1]
            fetched.append(name)
            return dsc if name.endswith(".dsc") else bodies[name]
        dest = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, dest)
        with mock.patch.object(lp, "fetch", side_effect=fetch):
            lp.ppa_debian("zim", "1:0.76.3-3a+gu7.1~26.10", self.PPA, dest, **kwargs)
        return dest, fetched

    def test_pool_url(self):
        self.assertEqual(lp.pool_url(self.PPA, "libunity"),
                         "https://ppa.launchpadcontent.net/c4pp4/g-unity7-staging/ubuntu/pool/main/libu/libunity/")
        self.assertEqual(lp.pool_url(self.PPA, "zim"),
                         "https://ppa.launchpadcontent.net/c4pp4/g-unity7-staging/ubuntu/pool/main/z/zim/")

    def test_only_the_debian_tarball(self):
        """The orig tarball, here of 900 MB, is not downloaded."""
        tar = self.debian_tar(**{"control": "Source: zim\n", "zim.links": "a b\n"})
        name = "zim_0.76.3-3a+gu7.1~26.10.debian.tar.xz"
        dsc = self.dsc(("zim_0.76.3.orig.tar.gz", 900 * 2**20, None), (name, len(tar), tar))
        dest, fetched = self.run_debian(dsc, {name: tar})
        self.assertEqual(fetched, ["zim_0.76.3-3a+gu7.1~26.10.dsc", name])
        with open(os.path.join(dest, "debian", "zim.links")) as f:
            self.assertEqual(f.read(), "a b\n")

    def test_a_large_source_without_a_debian_tarball(self):
        dsc = self.dsc(("zim_0.76.3-3a+gu7.1~26.10.tar.xz", 30 * 2**20, None))
        with self.assertRaisesRegex(ValueError, "the source has 30 MB and no separate debian tarball"):
            self.run_debian(dsc, {})

    def test_the_whole_source_is_unpacked_by_dpkg_source(self):
        body = b"native tarball"
        name = "zim_0.76.3-3a+gu7.1~26.10.tar.xz"

        def dpkg_source(command, **kwargs):
            self.assertEqual(command[:4], ["dpkg-source", "--no-check", "-x", "--skip-patches"])
            os.makedirs(os.path.join(command[-1], "debian"))
            return subprocess.CompletedProcess(command, 0, "", "")
        with mock.patch.object(lp.subprocess, "run", side_effect=dpkg_source):
            dest, fetched = self.run_debian(self.dsc((name, len(body), body)), {name: body})
        self.assertEqual(fetched, ["zim_0.76.3-3a+gu7.1~26.10.dsc", name])
        self.assertTrue(os.path.isdir(os.path.join(dest, "debian")))

    def test_checksums_and_file_names(self):
        name = "zim_0.76.3-3a+gu7.1~26.10.debian.tar.xz"
        with self.assertRaisesRegex(ValueError, "does not match the SHA256"):
            self.run_debian(self.dsc((name, 3, b"abc")), {name: b"abd"})
        with self.assertRaisesRegex(ValueError, "unexpected line"):
            lp.dsc_files(self.dsc(("../evil.debian.tar.xz", 3, b"abc")).decode())


class GitHub(unittest.TestCase):
    def test_get_is_tried_again_after_a_server_error(self):
        response = mock.MagicMock()
        response.read.return_value = b'{"ok": true}'
        response.__enter__.return_value = response
        error = urllib.error.HTTPError("https://api.github.com/x", 502, "Bad Gateway", {}, None)
        self.addCleanup(error.close)
        with mock.patch.dict(os.environ, {"GITHUB_TOKEN": "t"}), \
                mock.patch.object(approve.urllib.request, "urlopen", side_effect=[error, response]), \
                mock.patch.object(approve.time, "sleep"):
            self.assertEqual(approve.github("GET", "/x"), {"ok": True})

    def test_post_is_not_tried_again_after_a_timeout(self):
        with mock.patch.dict(os.environ, {"GITHUB_TOKEN": "t"}), \
                mock.patch.object(approve.urllib.request, "urlopen", side_effect=TimeoutError()), \
                mock.patch.object(approve.time, "sleep") as sleep:
            with self.assertRaises(TimeoutError):
                approve.github("POST", "/x", {"body": "b"})
        sleep.assert_not_called()


class SecurityFix(unittest.TestCase):
    upstream = lp.parse_changelog(CHANGELOG)["upstream"]

    def test_cve_since_main(self):
        self.assertTrue(approve.security_fix(self.upstream, "7.7.1-0ubuntu3"))

    def test_same_base(self):
        self.assertFalse(approve.security_fix(self.upstream, "7.7.1-0ubuntu4"))

    def test_advisory_only_before_main(self):
        self.assertFalse(approve.security_fix([["7.7.1-0ubuntu3", False], ["7.7.1-0ubuntu2", True]],
                                              "7.7.1-0ubuntu2"))

    def test_main_newer_than_entries(self):
        self.assertFalse(approve.security_fix(self.upstream, "7.7.1-0ubuntu5"))


class DescribeChanges(unittest.TestCase):
    def test_new_package(self):
        self.assertEqual(approve.describe_changes({"a": "1"}, None), "new package")

    def test_changes(self):
        self.assertEqual(approve.describe_changes({"a": "2", "b": "1"}, {"a": "1", "c": "1"}),
                         "added: b; updated: a; removed: c")

    def test_no_change(self):
        self.assertEqual(approve.describe_changes({"a": "1"}, {"a": "1"}), "")


class PortPattern(unittest.TestCase):
    def test_ebuild(self):
        pattern = approve.port_pattern("unity-base/unity")
        self.assertTrue(pattern.match("unity-base/unity/unity-7.7.1-r261008.ebuild"))
        self.assertFalse(pattern.match("unity-base/unity/files/fix.patch"))
        self.assertFalse(pattern.match("unity-base/unity/Manifest"))
        self.assertFalse(pattern.match("unity-base/unity-settings/unity-settings-1.ebuild"))

    def test_ehooks_with_slot(self):
        pattern = approve.port_pattern("ehooks/www-client/firefox:rapid")
        self.assertTrue(pattern.match("ehooks/www-client/firefox:rapid/firefox.ehooks"))
        self.assertTrue(pattern.match("ehooks/www-client/firefox-160:rapid/firefox.ehooks"))
        self.assertFalse(pattern.match("ehooks/www-client/firefox:rapid/files/unity-menubar.patch"))
        self.assertFalse(pattern.match("ehooks/www-client/firefox:esr/firefox.ehooks"))
        self.assertFalse(pattern.match("ehooks/www-client/firefox-bin/firefox-bin.ehooks"))

    def test_ehooks_without_slot(self):
        pattern = approve.port_pattern("ehooks/mail-client/thunderbird")
        self.assertTrue(pattern.match("ehooks/mail-client/thunderbird-159/thunderbird.ehooks"))
        self.assertFalse(pattern.match("ehooks/mail-client/thunderbird-bin/thunderbird-bin.ehooks"))

    def test_variants(self):
        pattern = approve.port_pattern("unity-base/unity", ["set-desktop-name.patch"])
        self.assertTrue(pattern.match("unity-base/unity/unity-7.7.1-r261008.ebuild"))
        self.assertTrue(pattern.match("unity-base/unity/files/set-desktop-name.patch"))
        self.assertFalse(pattern.match("unity-base/unity/files/set-desktop-name.patch.orig"))
        self.assertFalse(pattern.match("unity-base/unity/files/other.patch"))
        self.assertFalse(pattern.match("unity-base/unity/Manifest"))
        pattern = approve.port_pattern("ehooks/x11-terms/mate-terminal", ["add-unity-list.patch"])
        self.assertTrue(pattern.match("ehooks/x11-terms/mate-terminal/files/add-unity-list.patch"))
        self.assertFalse(pattern.match("ehooks/x11-terms/mate-terminal/files/other.patch"))

    def test_follow(self):
        patterns = approve.follow_patterns({"overlay_pkg": "unity-base/unity-meta",
                                            "follow": ["unity-lens/unity-lens-meta"]})
        self.assertTrue(any(p.match("unity-lens/unity-lens-meta/unity-lens-meta-1.ebuild") for p in patterns))
        self.assertTrue(any(p.match("unity-base/unity-meta/unity-meta-1.ebuild") for p in patterns))
        self.assertFalse(approve.follow_patterns({"overlay_pkg": "", "follow": []}))


def state(**sections):
    result = approve.load_state(None)
    result.update(sections)
    return result


def sha256(path):
    return hashlib.sha256(path.encode()).hexdigest()


class Commands(unittest.TestCase):
    def test_reject(self):
        s = state(review={"unity": {"version": "1+gu7.2~26.10", "base": "1", "input": "abc"}})
        messages = approve.do_reject(s, ["unity", "hud"])
        self.assertEqual(s["review"], {})
        self.assertEqual(s["rejected"], {"unity": {"base": "1", "input": "abc"}})
        self.assertIn("`hud`: not waiting for review", messages[1])

    def test_upload_refuses_an_artifact_of_another_version(self):
        s = state(review={"unity": {"source": "unity", "version": "1-1+gu7.2~26.10", "fingerprint": "f",
                                    "input": "x", "run_id": "5", "artifact": "source-unity"}})

        def download(run_id, name, target):
            os.makedirs(target)
            with open(os.path.join(target, "result.env"), "w") as f:
                f.write("STATUS=built\nVERSION=1-1+gu7.3~26.10\nFINGERPRINT=f\nINPUT=x\n")
            return True
        real_run = subprocess.run

        def run(cmd, *args, **kwargs):
            if cmd[0].endswith("/upload.sh"):
                raise AssertionError("no upload")
            return real_run(cmd, *args, **kwargs)
        with mock.patch.dict(approve.CONFIG, series="tenacious"), \
                mock.patch.object(lp, "ppa_latest", return_value={"version": "1-1+gu7.1~26.10"}), \
                mock.patch.object(approve, "download_artifact", side_effect=download), \
                mock.patch.object(approve.subprocess, "run", side_effect=run):
            messages = approve.do_upload(None, s, ["unity"], {"unity": {"input": "x"}})
            ## After a change of the port, a build without force
            changed = approve.do_upload(None, s, ["unity"], {"unity": {"input": "y"}})
        self.assertIn("does not match the reviewed version (VERSION)", messages[0])
        ## Only in the series of the issue
        self.assertIn("-f packages=unity -f series=tenacious -f force=true`", messages[0])
        self.assertIn("-f packages=unity -f series=tenacious`", changed[0])
        self.assertIn("unity", s["review"])

    def test_upload_without_names_only_before_the_command(self):
        s = state(review={
            "later": {"version": "1+gu7.1~26.10", "input": "x", "added": "2026-11-17T21:30:00Z"},
            "changed": {"version": "1+gu7.1~26.10", "input": "old", "added": "2026-11-17T21:00:00Z"},
        })
        pkgs = {"later": {"input": "x"}, "changed": {"input": "new"}}
        messages = approve.do_upload(None, s, [], pkgs, before="2026-11-17T21:10:00Z")
        self.assertEqual(len(messages), 2)
        self.assertIn("`later`: added for review after the command", messages[0])
        self.assertIn("`changed`: the port or the overlay changed after the review", messages[1])
        self.assertIn("later", s["review"])

    def test_upload_with_names_only_before_the_command(self):
        s = state(review={"later": {"version": "1+gu7.1~26.10", "input": "x", "added": "2026-11-17T21:30:00Z"}})
        messages = approve.do_upload(None, s, ["later"], {"later": {"input": "x"}}, before="2026-11-17T21:10:00Z")
        self.assertIn("`later`: added for review after the command", messages[0])
        self.assertIn("later", s["review"])

    def test_upload_of_a_named_version(self):
        s = state(review={"eog": {"source": "eog", "version": "50.3-1a+gu7.2~26.10", "input": "x"}})
        with mock.patch.object(lp, "ppa_latest", return_value={"version": "50.3-1a+gu7.2~26.10"}):
            messages = approve.do_upload(None, s, ["eog=50.3-1a+gu7.1~26.10"], {"eog": {"input": "x"}})
            self.assertIn("`50.3-1a+gu7.2~26.10` is waiting for review, not `50.3-1a+gu7.1~26.10`", messages[0])
            self.assertIn("eog", s["review"])
            messages = approve.do_upload(None, s, ["eog=50.3-1a+gu7.2~26.10"], {"eog": {"input": "x"}})
        self.assertIn("staging already has `50.3-1a+gu7.2~26.10`", messages[0])

    def test_upload_keeps_a_version_lower_than_staging(self):
        s = state(review={"eog": {"source": "eog", "version": "50.3-1a+gu7.1~26.10", "input": "x"}})
        with mock.patch.object(lp, "ppa_latest", return_value={"version": "50.3-1+gu7.3~26.10"}):
            messages = approve.do_upload(None, s, ["eog"], {"eog": {"input": "x"}})
        self.assertIn("staging has the higher version `50.3-1+gu7.3~26.10`", messages[0])
        self.assertIn("/reject eog", messages[0])
        self.assertIn("eog", s["review"])

    def test_upload_records_the_input_for_plan_sh(self):
        s = state(review={"unity": {"source": "unity", "version": "1-1+gu7.2~26.10", "base": "1-1",
                                    "fingerprint": "f", "input": "x", "run_id": "5", "artifact": "source-unity"}})

        targets, uploads = [], []

        def download(run_id, name, target):
            targets.append(target)
            os.makedirs(target)
            with open(os.path.join(target, "result.env"), "w") as f:
                f.write("STATUS=built\nVERSION=1-1+gu7.2~26.10\nFINGERPRINT=f\nINPUT=x\n")
            return True
        real_run = subprocess.run

        def run(cmd, *args, **kwargs):
            if cmd[0].endswith("/upload.sh"):
                uploads.append((cmd[1:], kwargs["env"]["BUILD_DIR"]))
                return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
            return real_run(cmd, *args, **kwargs)
        ## The issue of the second series: upload.sh reads the build of its series
        with mock.patch.dict(approve.CONFIG, series="tenacious"), \
                mock.patch.object(lp, "ppa_latest", return_value={"version": "1-1+gu7.1~26.10"}), \
                mock.patch.object(approve, "download_artifact", side_effect=download), \
                mock.patch.object(approve.subprocess, "run", side_effect=run), \
                mock.patch.object(approve, "wait_for_staging", return_value=[]):
            messages = approve.do_upload(None, s, ["unity"], {"unity": {"input": "x"}})
        self.assertIn("uploaded to `ppa:", messages[0])
        self.assertEqual(uploads[0][0], ["--series", "tenacious", "unity"])
        self.assertEqual(targets[0], os.path.join(uploads[0][1], "tenacious", "unity"))
        self.assertEqual(s["uptodate"]["unity"], {"version": "1-1+gu7.2~26.10", "base": "1-1", "input": "x"})

    def test_upload_notes_a_version_that_staging_does_not_list_yet(self):
        s = state(review={name: {"source": name, "version": "1-1+gu7.2~26.10", "base": "1-1", "fingerprint": "f",
                                 "input": "x", "run_id": "5", "artifact": "source-" + name}
                          for name in ("hud", "unity")})

        def download(run_id, name, target):
            os.makedirs(target)
            with open(os.path.join(target, "result.env"), "w") as f:
                f.write("STATUS=built\nVERSION=1-1+gu7.2~26.10\nFINGERPRINT=f\nINPUT=x\n")
            return True
        real_run = subprocess.run

        def run(cmd, *args, **kwargs):
            if cmd[0].endswith("/upload.sh"):
                return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
            return real_run(cmd, *args, **kwargs)
        with mock.patch.object(lp, "ppa_latest", return_value={"version": "1-1+gu7.1~26.10"}), \
                mock.patch.object(approve, "download_artifact", side_effect=download), \
                mock.patch.object(approve.subprocess, "run", side_effect=run), \
                mock.patch.object(approve.time, "sleep") as sleep, \
                mock.patch.object(approve, "wait_for_staging", return_value=["unity"]) as wait:
            messages = approve.do_upload(None, s, ["hud", "unity"], {"hud": {"input": "x"}, "unity": {"input": "x"}})
        ## The pause only between the uploads, then the wait for both
        sleep.assert_called_once_with(approve.UPLOAD_PAUSE)
        wait.assert_called_once_with({"hud": ("hud", "1-1+gu7.2~26.10"), "unity": ("unity", "1-1+gu7.2~26.10")})
        self.assertNotIn("Staging does not list", messages[0])
        self.assertIn("`unity` `1-1+gu7.2~26.10` uploaded to `ppa:", messages[1])
        self.assertIn("Staging does not list it yet, so a later update of the issue adds it", messages[1])

    def test_upload_sh_reads_the_build_of_its_series(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, "tenacious", "unity"))
            with open(os.path.join(tmp, "tenacious", "unity", "result.env"), "w") as f:
                f.write("STATUS=uptodate\n")
            proc = subprocess.run([os.path.join(ROOT, "scripts", "upload.sh"), "--series", "tenacious", "--simulate",
                                   "unity"], env=dict(os.environ, BUILD_DIR=tmp, GPG_KEY_ID="test"),
                                  capture_output=True, text=True)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("unity was not built (uptodate)", proc.stdout + proc.stderr)

    def test_the_artifact_is_asked_for_by_name(self):
        """A ppa.yml run of two series can have more artifacts than one page."""
        archive = io.BytesIO()
        with zipfile.ZipFile(archive, "w") as z:
            z.writestr("result.env", "STATUS=built\n")
        paths = []

        def github(method, path, data=None, raw=False):
            paths.append(path)
            if raw:
                return archive.getvalue()
            return {"artifacts": [{"name": "source-tenacious-unity", "expired": False,
                                   "archive_download_url": "https://example.org/zip"}]}
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(approve, "github", side_effect=github):
            self.assertTrue(approve.download_artifact("5", "source-tenacious-unity", os.path.join(tmp, "a")))
            self.assertTrue(os.path.exists(os.path.join(tmp, "a", "result.env")))
        self.assertTrue(paths[0].endswith("/actions/runs/5/artifacts?name=source-tenacious-unity&per_page=100"))

    def test_command_time(self):
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            json.dump({"comment": {"created_at": "2026-11-17T21:27:21Z"}}, f)
        try:
            with mock.patch.dict(os.environ, {"GITHUB_EVENT_PATH": f.name}):
                self.assertEqual(approve.command_time(), "2026-11-17T21:27:21Z")
        finally:
            os.unlink(f.name)
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertIsNone(approve.command_time())

    def test_command_time_from_workflow_dispatch(self):
        """A command from workflow_dispatch counts from the creation of its run,
        and a GitHub error stops it."""
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            json.dump({"inputs": {"command": "/upload", "series": "", "check": False}}, f)
        env = {"GITHUB_EVENT_PATH": f.name, "GITHUB_EVENT_NAME": "workflow_dispatch", "GITHUB_RUN_ID": "5"}
        try:
            with mock.patch.dict(os.environ, env), \
                    mock.patch.object(approve, "github", return_value={"created_at": "2026-12-03T07:30:20Z"}) as gh:
                self.assertEqual(approve.command_time(), "2026-12-03T07:30:20Z")
            self.assertEqual(gh.call_args.args, ("GET", "/repos/c4pp4/g-unity7/actions/runs/5"))
            with mock.patch.dict(os.environ, env), \
                    mock.patch.object(approve, "github", side_effect=urllib.error.URLError("down")):
                with self.assertRaises(urllib.error.URLError):
                    approve.command_time()
        finally:
            os.unlink(f.name)

    def test_ported(self):
        s = state(drift={"unity": {"value": "c" * 40, "text": "x"},
                         "ubuntu-unity-meta": {"value": "0.31", "text": "y"}})
        messages = approve.do_ported(s, ["unity", "hud"])
        self.assertEqual(s["ported"], {"unity": "c" * 40})
        self.assertIn("ubuntu-unity-meta", s["drift"])
        self.assertIn("`hud`: nothing to check", messages[1])
        approve.do_ported(s, ["all"])
        self.assertEqual(s["drift"], {})
        self.assertEqual(s["ported"]["ubuntu-unity-meta"], "0.31")


class WaitForStaging(unittest.TestCase):
    """After the uploads, the issue is updated when staging lists the new
    versions: Launchpad lists an upload only after it has processed it."""

    def wait(self, uploaded, listings):
        """Return the names that staging does not list, the number of listings
        and the pauses, with a clock that only the pauses move."""
        clock = [1000.0]
        sleeps = []

        def sleep(seconds):
            sleeps.append(seconds)
            clock[0] += seconds
        with mock.patch.object(lp, "ppa_sources", side_effect=listings) as sources, \
                mock.patch.object(approve.time, "monotonic", side_effect=lambda: clock[0]), \
                mock.patch.object(approve.time, "sleep", side_effect=sleep), \
                mock.patch("sys.stderr", new=io.StringIO()):
            missing = approve.wait_for_staging(uploaded)
        return missing, sources.call_count, sleeps

    def test_waits_until_staging_lists_the_versions(self):
        uploaded = {"hud": ("hud", "2-1+gu7.3~26.10"), "unity": ("unity", "1-1+gu7.2~26.10")}
        ## A higher version counts as listed
        listings = [{"hud": {"version": "2-1+gu7.4~26.10"}, "unity": {"version": "1-1+gu7.1~26.10"}},
                    {"hud": {"version": "2-1+gu7.4~26.10"}, "unity": {"version": "1-1+gu7.2~26.10"}}]
        self.assertEqual(self.wait(uploaded, listings), ([], 2, [approve.STAGING_POLL]))

    def test_gives_up_after_staging_wait(self):
        polls = approve.STAGING_WAIT // approve.STAGING_POLL + 1
        missing, count, sleeps = self.wait({"unity": ("unity", "1-1+gu7.2~26.10")},
                                           [{"unity": {"version": "1-1+gu7.1~26.10"}}] * polls)
        self.assertEqual((missing, count, sum(sleeps)), (["unity"], polls, approve.STAGING_WAIT))

    def test_a_launchpad_error_ends_the_wait(self):
        missing, count, sleeps = self.wait({"unity": ("unity", "1-1+gu7.2~26.10"), "hud": ("hud", "2-1+gu7.3~26.10")},
                                           urllib.error.URLError("down"))
        self.assertEqual((missing, count, sleeps), (["hud", "unity"], 1, []))

    def test_nothing_uploaded(self):
        self.assertEqual(self.wait({}, []), ([], 0, []))


class CheckDrift(unittest.TestCase):
    pkgs = {
        "unity": {"source": "unity", "overlay_pkg": "unity-base/unity", "ubuntu_src": "unity",
                  "derived": False, "older": False},
        "hud": {"source": "hud", "overlay_pkg": "unity-base/hud", "ubuntu_src": "hud",
                "derived": False, "older": False},
        "nemo-engrampa": {"source": "nemo-engrampa", "overlay_pkg": "gnome-extra/nemo-engrampa",
                          "ubuntu_src": "nemo-fileroller", "derived": True, "older": False},
        "unity-docs": {"source": "unity-docs", "overlay_pkg": "", "ubuntu_src": "ubuntu-docs",
                       "derived": True, "older": True},
        "unity-scope-audacious": {"source": "unity-scope-audacious", "overlay_pkg": "",
                                  "ubuntu_src": "unity-scope-audacious", "derived": False, "older": True},
    }

    def run_check(self, s, versions, pkgs=None, new_dirs=(),
                  files=("unity-base/unity/unity-7.7.1-r261008.ebuild", "unity-base/unity/files/a.patch",
                         "eclass/ubuntu-versionator.eclass"), renames=None):
        with mock.patch.object(approve, "overlay_head", return_value="h" * 40), \
                mock.patch.object(approve, "overlay_changes",
                                  return_value=(list(files), renames or {}, "https://example.org/c")), \
                mock.patch.object(approve, "last_change", side_effect=lambda base, head, paths: " ".join(paths)), \
                mock.patch.object(approve, "overlay_new_dirs", return_value=list(new_dirs)), \
                mock.patch.object(approve, "check_behind"), \
                mock.patch.object(lp, "ubuntu_version", side_effect=lambda source, series: versions.get(source, (None, None))):
            approve.check_drift(s, pkgs or self.pkgs)

    def test_changes(self):
        s = state()
        self.run_check(s, {"ubuntu-unity-meta": ("0.30", "Release"),
                           "nemo-engrampa": ("1.0-1", "Release"),
                           "ubuntu-docs": ("26.10.1ubuntu", "Release"),
                           "unity-scope-audacious": ("0.2-0ubuntu1", "Release")})
        self.assertEqual(sorted(s["drift"]), ["archive:nemo-engrampa", "archive:unity-scope-audacious",
                                              "eclass", "unity"])
        self.assertIn("1 file since `611f038`", s["drift"]["unity"]["text"])
        self.assertEqual(s["drift"]["unity"]["last_change"], "unity-base/unity/unity-7.7.1-r261008.ebuild")
        self.assertNotIn("last_change", s["drift"]["archive:nemo-engrampa"])
        self.assertEqual(s["ported"]["ubuntu-unity-meta"], "0.30")

    def test_overlay_changes_only_in_the_issue_of_the_overlay_series(self):
        """Only the issue of CONFIG["overlay_series"] shows the overlay changes;
        the issue of another series shows the archive items and its seeds. A
        new issue compares the seeds with SEEDS_CHECKED."""
        self.assertEqual(approve.CONFIG["overlay_series"], approve.CONFIG["all_series"][0])
        s = state()
        with mock.patch.dict(approve.CONFIG, series="tenacious", overlay_series="stonking"), \
                mock.patch.object(approve, "overlay_drift", side_effect=AssertionError("overlay checked")):
            self.run_check(s, {"ubuntu-unity-meta": ("0.31", "Release"),
                               "nemo-engrampa": ("1.0-1", "Release")}, new_dirs=["unity-base/new"])
        self.assertEqual(sorted(s["drift"]), ["archive:nemo-engrampa", "ubuntu-unity-meta"])
        self.assertIn(f"`0.31` instead of `{approve.SEEDS_CHECKED}`", s["drift"]["ubuntu-unity-meta"]["text"])
        self.assertNotIn("overlay_checked", s)

    def test_a_new_overlay_series_takes_over_the_checked_overlay_items(self):
        """When another series becomes the overlay series, its issue takes over
        the overlay commits that /ported recorded in the issue that checked the
        overlay last, but not the seeds and archive items of that series."""
        old = state(ported={"unity": "a" * 40, "eclass": "h" * 40, "overlay:new": "h" * 40,
                            "ubuntu-unity-meta": "0.29", "archive:nemo-engrampa": "older"},
                    overlay_checked="2026-12-01T00:00:00Z")
        issues = {"stonking": {"number": 1, "body": f"<!-- g-unity7-state\n{approve.encode_state(old)}\n-->"}}
        s = state()
        with mock.patch.dict(approve.CONFIG, series="tenacious", overlay_series="tenacious",
                             all_series=["stonking", "tenacious"]), \
                mock.patch.object(approve, "find_issue", side_effect=lambda series=None: issues.get(series)) as find:
            self.run_check(s, {"ubuntu-unity-meta": ("0.30", "Release")})
            self.assertEqual(s["ported"]["unity"], "a" * 40)
            self.assertEqual(s["ported"]["ubuntu-unity-meta"], approve.SEEDS_CHECKED)
            self.assertNotIn("archive:nemo-engrampa", s["ported"])
            self.assertEqual(sorted(s["drift"]), ["unity"])
            self.assertIn("1 file since `aaaaaaa`", s["drift"]["unity"]["text"])
            self.assertTrue(s["overlay_checked"])
            ## Only once
            find.reset_mock()
            self.run_check(s, {"ubuntu-unity-meta": ("0.30", "Release")})
            find.assert_not_called()

    def test_checked_items_and_new_seeds(self):
        s = state(ported={"unity": "h" * 40, "eclass": "h" * 40, "ubuntu-unity-meta": "0.30",
                          "archive:nemo-engrampa": "Ubuntu has a source `nemo-engrampa` (`1.0-1`), "
                                                   "the name of this derived source"})
        self.run_check(s, {"ubuntu-unity-meta": ("0.31", "Release"),
                           "nemo-engrampa": ("1.0-1", "Release")})
        self.assertEqual(sorted(s["drift"]), ["ubuntu-unity-meta"])

    def test_render(self):
        s = state()
        self.run_check(s, {"ubuntu-unity-meta": ("0.30", "Release")})
        body = approve.render(s)
        self.assertIn("## Overlay and archive changes to check", body)
        self.assertIn("- `unity`: 1 file since `611f038`: [`unity-base/unity/unity-7.7.1-r261008.ebuild`]"
                      f"(https://example.org/c#diff-{sha256('unity-base/unity/unity-7.7.1-r261008.ebuild')})", body)

    def test_changes_of_packages_that_no_port_follows(self):
        files = ("ehooks/media-gfx/shotwell/files/global-menu.patch", "ehooks/gui-libs/libadwaita:1/a.ehooks",
                 "unity-base/unity/unity-7.7.1-r261008.ebuild", "profiles/gentoo-unity7.use",
                 "unity-indicators/indicator-new/indicator-new-1.ebuild")
        s = state()
        self.run_check(s, {"ubuntu-unity-meta": ("0.30", "Release")}, new_dirs=["unity-indicators/indicator-new"],
                       files=files)
        self.assertIn("overlay:other", s["drift"])
        self.assertEqual(s["drift"]["overlay:other"]["last_change"],
                         "ehooks/media-gfx/shotwell/files/global-menu.patch ehooks/gui-libs/libadwaita:1/a.ehooks")
        self.assertIn("of packages that no port follows: [`ehooks/gui-libs/libadwaita:1`]"
                      f"(https://example.org/c#diff-{sha256('ehooks/gui-libs/libadwaita:1/a.ehooks')}), "
                      "[`ehooks/media-gfx/shotwell`]"
                      f"(https://example.org/c#diff-{sha256('ehooks/media-gfx/shotwell/files/global-menu.patch')})",
                      s["drift"]["overlay:other"]["text"])
        self.assertNotIn("unity-base/unity", s["drift"]["overlay:other"]["text"])
        self.assertNotIn("indicator-new", s["drift"]["overlay:other"]["text"])
        ## /ported overlay:other records the commit
        s = state(ported={"overlay:other": "h" * 40, "overlay:new": "h" * 40})
        self.run_check(s, {"ubuntu-unity-meta": ("0.30", "Release")}, new_dirs=["unity-indicators/indicator-new"],
                       files=files)
        self.assertNotIn("overlay:other", s["drift"])

    def test_variants_follow_and_new_packages(self):
        pkgs = dict(self.pkgs)
        pkgs["unity"] = dict(pkgs["unity"], variants=["set-desktop-name.patch"])
        pkgs["g-unity7-meta"] = {"source": "g-unity7-meta", "overlay_pkg": "unity-base/unity-meta",
                                 "follow": ["unity-lens/unity-lens-meta"], "ubuntu_src": "",
                                 "derived": False, "older": False}
        s = state()
        self.run_check(s, {"ubuntu-unity-meta": ("0.30", "Release")}, pkgs,
                       new_dirs=["unity-base/unity", "unity-indicators/indicator-new"],
                       files=["unity-base/unity/files/set-desktop-name.patch", "unity-base/unity/files/b.patch",
                              "unity-lens/unity-lens-meta/unity-lens-meta-2.ebuild"])
        self.assertEqual(sorted(s["drift"]), ["g-unity7-meta", "overlay:new", "unity"])
        self.assertIn("`unity-base/unity/files/set-desktop-name.patch`", s["drift"]["unity"]["text"])
        self.assertNotIn("b.patch", s["drift"]["unity"]["text"])
        self.assertIn("`unity-indicators/indicator-new`", s["drift"]["overlay:new"]["text"])
        self.assertNotIn("unity-base/unity`", s["drift"]["overlay:new"]["text"])
        self.assertEqual(s["drift"]["overlay:new"]["last_change"], "unity-indicators/indicator-new")

    def test_links_to_the_diffs(self):
        """A renamed file, such as the ebuild of a revision bump, is one change
        that links to the diff under its new name. A package that no port
        follows links to its first file in the comparison, or to the new name
        of a file that left it."""
        url = "https://example.org/c"
        old, new = "unity-base/unity/unity-7.7.1-r261008.ebuild", "unity-base/unity/unity-7.7.1-r261009.ebuild"
        moved = ("ehooks/mail-client/thunderbird-159/01-pre_src_prepare.ehooks",
                 "ehooks/gui-libs/libadwaita:1/03-pre_src_prepare.ehooks")
        files = ["ehooks/gui-libs/libadwaita:1/02-pre_src_prepare.ehooks", moved[1], moved[0], old, new]
        s = state()
        self.run_check(s, {"ubuntu-unity-meta": ("0.30", "Release")}, files=files,
                       renames={old: (old, new), new: (old, new), moved[0]: moved, moved[1]: moved})
        self.assertEqual(s["drift"]["unity"]["text"],
                         f"1 file since `611f038`: [`{old}` → `unity-7.7.1-r261009.ebuild`]({url}#diff-{sha256(new)})")
        self.assertEqual(s["drift"]["overlay:other"]["text"],
                         "changes since `611f038` of packages that no port follows: "
                         f"[`ehooks/gui-libs/libadwaita:1`]({url}#diff-{sha256(files[0])}), "
                         f"[`ehooks/mail-client/thunderbird-159`]({url}#diff-{sha256(moved[1])})")

    def test_file_links(self):
        """At most five links, a file moved to another directory with its whole
        new name."""
        url = "https://example.org/c"
        moved = ("unity-base/unity/files/x.patch", "unity-base/hud/files/x.patch")
        files = [moved[1], *(f"unity-base/unity/f{i}" for i in range(5)), moved[0]]
        number, links = approve.file_links(files, {moved[0]: moved, moved[1]: moved}, url)
        self.assertEqual(number, 6)
        self.assertTrue(links.startswith(f"[`{moved[0]}` → `{moved[1]}`]({url}#diff-{sha256(moved[1])}), "
                                         f"[`unity-base/unity/f0`]({url}#diff-{sha256('unity-base/unity/f0')}), "))
        self.assertTrue(links.endswith(f"[`unity-base/unity/f3`]({url}#diff-{sha256('unity-base/unity/f3')}), …"))
        self.assertEqual(approve.file_links(files[1:2], {}, url),
                         (1, f"[`unity-base/unity/f0`]({url}#diff-{sha256('unity-base/unity/f0')})"))


class OverlayChanges(unittest.TestCase):
    """overlay_changes with a git repository: the changed files with both names
    of a renamed file, the renames that git finds, and the comparison."""

    def git(self, *args):
        env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.org",
                   GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.org")
        return subprocess.run(["git", "-C", self.tmp, *args], env=env, capture_output=True, text=True,
                              check=True).stdout.strip()

    def write(self, path, text):
        path = os.path.join(self.tmp, path)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write(text)

    def test_renames(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        old, new = "unity-base/unity/unity-1-r1.ebuild", "unity-base/unity/unity-1-r2.ebuild"
        ebuild = "".join(f"line {i}\n" for i in range(20))
        self.git("init", "-q")
        self.write(old, ebuild)
        self.write("unity-base/unity/files/a.patch", "a\n")
        self.write("ehooks/gui-libs/libadwaita:1/01.ehooks", "x\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "base")
        base = self.git("rev-parse", "HEAD")
        self.git("mv", old, new)
        self.write(new, ebuild + "line 20\n")
        self.git("rm", "-q", "unity-base/unity/files/a.patch")
        self.write("ehooks/gui-libs/libadwaita:1/01.ehooks", "y\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "head")
        head = self.git("rev-parse", "HEAD")
        self.write("README.md", "r\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "other")
        other = self.git("rev-parse", "HEAD")
        with mock.patch.dict(os.environ, OVERLAY_DIR=self.tmp):
            files, renames, url = approve.overlay_changes(base, head)
            ## The last change of an item, not the last overlay commit
            self.assertEqual(approve.last_change(base, other, [old, new]), head)
            self.assertEqual(approve.last_change(base, other, ["ehooks/gui-libs/libadwaita:1"]), head)
            self.assertEqual(approve.last_change(base, other, ["README.md"]), other)
        self.assertEqual(files, ["ehooks/gui-libs/libadwaita:1/01.ehooks", "unity-base/unity/files/a.patch",
                                 old, new])
        self.assertEqual(renames, {old: (old, new), new: (old, new)})
        self.assertEqual(url, f"https://github.com/c4pp4/gentoo-unity7/compare/{base[:12]}...{head[:12]}")


class CheckBehind(unittest.TestCase):
    pkgs = {
        "firefox": {"source": "firefox", "ubuntu_src": "firefox", "debian_suite": "sid", "ubuntu_series": "",
                    "local": False, "hold": ""},
        "unity": {"source": "unity", "ubuntu_src": "unity", "debian_suite": "", "ubuntu_series": "",
                  "local": False, "hold": ""},
        "hud": {"source": "hud", "ubuntu_src": "hud", "debian_suite": "", "ubuntu_series": "",
                "local": False, "hold": ""},
        "nux": {"source": "nux", "ubuntu_src": "nux", "debian_suite": "", "ubuntu_series": "",
                "local": False, "hold": "until a patch applies"},
        "zim": {"source": "zim", "ubuntu_src": "zim", "debian_suite": "", "ubuntu_series": "",
                "local": False, "hold": ""},
        "g-unity7-meta": {"source": "g-unity7-meta", "ubuntu_src": "", "local": True, "hold": ""},
    }
    staging = {"firefox": {"version": "160.0-1+gu7.1~26.10"}, "unity": {"version": "7.7.1-0ubuntu3+gu7.6~26.10"},
               "hud": {"version": "1-1+gu7.1~26.10"}, "nux": {"version": "4-1+gu7.1~26.10"},
               "zim": {"version": "0.76-1+gu7.1~26.10"}, "g-unity7-meta": {"version": "1+gu7.23~26.10"}}
    ubuntu = {"unity": ("7.7.1-0ubuntu4", "Security"), "hud": ("1-1", "Release"), "nux": ("4-2", "Release"),
              "zim": ("0.76-2", "Release")}

    def test_behind(self):
        s = state(review={"zim": {"base": "0.76-2"}}, behind={"unity": {"since": "2026-11-20T00:00:00Z"}},
                  uptodate={"hud": {"version": "1-1+gu7.1~26.10", "base": "1-1", "input": "a"},
                            "firefox": {"version": "159.0-1+gu7.1~26.10", "base": "159.0-1", "input": "b"},
                            "gone": {"version": "1+gu7.1~26.10", "base": "1", "input": "c"}})
        with mock.patch.object(lp, "ppa_sources", return_value=self.staging), \
                mock.patch.object(lp, "debian_version", return_value=("160.0.1-1", "unstable")) as debian, \
                mock.patch.object(lp, "ubuntu_version", side_effect=lambda source, series: self.ubuntu[source]), \
                mock.patch.object(approve, "mozilla_release", return_value="161.0") as release:
            approve.check_behind(s, self.pkgs)
        debian.assert_called_once_with("firefox", ["sid"])
        release.assert_called_once_with("firefox")
        self.assertEqual(s["mozilla"]["firefox"]["release"], "161.0")
        self.assertEqual(s["mozilla"]["firefox"]["debian"], "160.0.1-1")
        self.assertEqual(sorted(s["behind"]), ["firefox", "nux", "unity"])
        self.assertEqual(s["behind"]["unity"]["since"], "2026-11-20T00:00:00Z")
        self.assertEqual(s["behind"]["firefox"]["base"], "160.0.1-1")
        self.assertEqual(s["behind"]["nux"]["hold"], "until a patch applies")
        self.assertEqual(sorted(s["uptodate"]), ["hud"])

    def test_mozilla_releases_only_in_the_issue_of_the_first_series(self):
        """The Mozilla releases do not depend on the series; a port that is
        behind is an item of each series."""
        s = state(mozilla={"firefox": {"release": "161.0", "debian": "160.0.1-1", "since": "2026-11-20T00:00:00Z"}})
        with mock.patch.dict(approve.CONFIG, series="tenacious", all_series=["stonking", "tenacious"]), \
                mock.patch.object(lp, "ppa_sources", return_value=self.staging), \
                mock.patch.object(lp, "debian_version", return_value=("160.0.1-1", "unstable")), \
                mock.patch.object(lp, "ubuntu_version", side_effect=lambda source, series: self.ubuntu[source]), \
                mock.patch.object(approve, "mozilla_release", side_effect=AssertionError("Mozilla asked")):
            approve.check_behind(s, self.pkgs)
        self.assertEqual(s["mozilla"], {})
        self.assertIn("firefox", s["behind"])

    def test_rows_after_a_day_and_failed_builds(self):
        now = approve.utc_now()
        s = state(behind={"unity": {"base": "2", "staging": "1+gu7.1~26.10", "hold": "", "since": "2026-11-20T00:00:00Z"},
                          "hud": {"base": "2", "staging": "1+gu7.1~26.10", "hold": "", "since": now}},
                  failed_builds={"nux": {"run_id": "9", "since": "2026-11-21T03:00:00Z"}})
        rows = approve.behind_rows(s)
        self.assertEqual(len(rows), 2)
        self.assertIn("`nux`: the build in `ppa.yml` failed", rows[0])
        self.assertIn("actions/runs/9", rows[0])
        self.assertIn("`unity`: `2` since 2026-11-20", rows[1])
        self.assertIn("## Behind Ubuntu and Debian", approve.render(s))

    def test_mozilla_release_after_three_days_and_plan_errors(self):
        now = approve.utc_now()
        s = state(mozilla={"firefox": {"release": "161.0", "debian": "160.0.1-1", "since": "2026-11-20T00:00:00Z"},
                           "thunderbird": {"release": "153.9.0esr", "debian": "1:153.8.0esr-1", "since": now}},
                  plan_errors={"hud": {"run_id": "8", "since": "2026-11-21T03:00:00Z", "error": "timed out"}})
        rows = approve.behind_rows(s)
        self.assertEqual(len(rows), 2)
        self.assertIn("`hud`: `ppa.yml` could not check it", rows[0])
        self.assertIn("`timed out`", rows[0])
        self.assertIn("`firefox`: Mozilla released `161.0`", rows[1])
        self.assertIn("Debian has `160.0.1-1`", rows[1])


class Plan(unittest.TestCase):
    """plan.sh with a stub lp.py: a package that the last build found up to
    date is skipped with the same base version and built for a new one."""
    STUB = """import json, os, sys
if sys.argv[1] == "ubuntu-version":
    if sys.argv[2] in os.environ.get("STUB_FAIL", "").split():
        sys.exit("lp.py: " + sys.argv[2] + ": The read operation timed out")
    print(os.environ["STUB_BASE"], "Release")
elif sys.argv[1] == "ppa-sources":
    series = sys.argv[sys.argv.index("--series") + 1]
    version = json.loads(os.environ.get("STUB_SOURCES", "{}")).get(series, os.environ["STUB_STAGING"])
    print(json.dumps({name: version for name in ("foo", "bar")}))
elif sys.argv[1] == "ppa-latest":
    print(json.dumps({"version": os.environ["STUB_STAGING"], "input": "other"}))
"""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        os.makedirs(os.path.join(self.tmp, "scripts"))
        for name in ("plan.sh", "lib.sh"):
            shutil.copy(os.path.join(ROOT, "scripts", name), os.path.join(self.tmp, "scripts"))
        shutil.copy(os.path.join(ROOT, "config.sh"), self.tmp)
        with open(os.path.join(self.tmp, "scripts", "lp.py"), "w") as f:
            f.write(self.STUB)
        os.makedirs(os.path.join(self.tmp, "packages", "foo"))
        with open(os.path.join(self.tmp, "packages", "foo", "package.sh"), "w") as f:
            f.write('OVERLAY_PKG="unity-base/foo"\nUBUNTU_SRC="foo"\n')
        os.makedirs(os.path.join(self.tmp, "overlay"))

    def plan(self, base, staging, uptodate, fail="", packages=(), errors=None, series=None, sources=None,
             rejected=None):
        state_file = os.path.join(self.tmp, "state.json")
        with open(state_file, "w") as f:
            json.dump({"uptodate": {"foo": uptodate}, "rejected": {"foo": rejected} if rejected else {}}, f)
        env = dict(os.environ, OVERLAY_DIR=os.path.join(self.tmp, "overlay"), STUB_BASE=base,
                   STUB_STAGING=staging, STUB_FAIL=fail, STUB_SOURCES=json.dumps(sources or {}))
        args = [os.path.join(self.tmp, "scripts", "plan.sh"), "--state", state_file]
        if series:
            args += ["--series", series]
        if errors:
            args += ["--errors", errors]
        out = subprocess.run(args + list(packages), env=env, capture_output=True, text=True, check=True).stdout
        return json.loads(out)

    def test_uptodate(self):
        input_hash = subprocess.run(["bash", "-c", "source scripts/lib.sh; load_package foo; input_hash overlay"],
                                    cwd=self.tmp, capture_output=True, text=True, check=True).stdout.strip()
        ## The version with the mark of the base (see VersionMark)
        uptodate = {"version": "1.0-1a+gu7.1~26.10", "base": "1.0-1", "input": input_hash}
        self.assertEqual(self.plan("1.0-1", "1.0-1a+gu7.1~26.10", uptodate), [])
        self.assertEqual(self.plan("1.0-2", "1.0-1a+gu7.1~26.10", uptodate), ["foo"])
        self.assertEqual(self.plan("1.0-1ubuntu0.1", "1.0-1a+gu7.1~26.10", uptodate), ["foo"])
        self.assertEqual(self.plan("1.0-1", "1.0-1a+gu7.1~26.10", dict(uptodate, input="other")), ["foo"])
        ## A version from before the mark is no longer current
        unmarked = dict(uptodate, version="1.0-1+gu7.1~26.10")
        self.assertEqual(self.plan("1.0-1", "1.0-1+gu7.1~26.10", unmarked), ["foo"])

    def test_a_package_that_cannot_be_checked_does_not_stop_the_others(self):
        os.makedirs(os.path.join(self.tmp, "packages", "bar"))
        with open(os.path.join(self.tmp, "packages", "bar", "package.sh"), "w") as f:
            f.write('OVERLAY_PKG="unity-base/bar"\nUBUNTU_SRC="bar"\n')
        errors = os.path.join(self.tmp, "errors.json")
        self.assertEqual(self.plan("1.0-2", "1.0-1+gu7.1~26.10", {}, fail="bar", errors=errors), ["foo"])
        with open(errors) as f:
            result = json.load(f)
        self.assertEqual(result["checked"], ["foo"])
        self.assertEqual(result["errors"], {"bar": "lp.py: bar: The read operation timed out"})
        with self.assertRaises(subprocess.CalledProcessError):
            self.plan("1.0-2", "1.0-1+gu7.1~26.10", {}, fail="foo bar")

    def test_series_file(self):
        """packages/<port>/series/<series>.sh is loaded after package.sh, and only
        the file of the series counts in its input hash."""
        with open(os.path.join(self.tmp, "config.sh"), "a") as f:
            f.write("SERIES+=( tenacious )\nSERIES_VERSION[tenacious]=27.04\n")

        def load(series, command="input_hash overlay"):
            return subprocess.run(["bash", "-c", f"source scripts/lib.sh; load_package foo {series}; {command}"],
                                  cwd=self.tmp, capture_output=True, text=True)
        before = {s: load(s).stdout for s in ("stonking", "tenacious")}
        os.makedirs(os.path.join(self.tmp, "packages", "foo", "series"))
        with open(os.path.join(self.tmp, "packages", "foo", "series", "stonking.sh"), "w") as f:
            f.write("PATCHES+=( old.patch )\n")
        self.assertNotEqual(load("stonking").stdout, before["stonking"])
        self.assertEqual(load("tenacious").stdout, before["tenacious"])
        self.assertEqual(load("stonking", 'echo "${PATCHES[*]}"').stdout, "old.patch\n")
        self.assertEqual(load("tenacious", 'echo "${PATCHES[*]}"').stdout, "\n")
        ## A file for a series that config.sh does not know stops the build
        with open(os.path.join(self.tmp, "packages", "foo", "series", "stoking.sh"), "w") as f:
            f.write("")
        result = load("stonking")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("not a series of config.sh", result.stderr)

    def test_a_newer_series_takes_the_higher_n_of_an_older_one(self):
        """A package that an older series has with the same base and a higher N
        is built again for the newer series (build-source.sh gives it that N),
        unless it was rejected there with this input."""
        with open(os.path.join(self.tmp, "config.sh"), "a") as f:
            f.write("SERIES+=( tenacious )\nSERIES_VERSION[tenacious]=27.04\n")
        load = "source scripts/lib.sh; load_package foo tenacious; input_hash overlay"
        input_hash = subprocess.run(["bash", "-c", load], cwd=self.tmp, capture_output=True, text=True,
                                    check=True).stdout.strip()
        newer = "1.0-1a+gu7.1~27.04"
        uptodate = {"version": newer, "base": "1.0-1", "input": input_hash}

        def plan(older, **kwargs):
            return self.plan("1.0-1", newer, uptodate, series="tenacious", sources={"stonking": older}, **kwargs)
        self.assertEqual(plan("1.0-1a+gu7.1~26.10"), [])
        self.assertEqual(plan("1.0-1a+gu7.2~26.10"), ["foo"])
        ## Another base in the older series does not count
        self.assertEqual(plan("1.0-0a+gu7.5~26.10"), [])
        self.assertEqual(plan("1.0-1a+gu7.2~26.10", rejected={"base": "1.0-1", "input": input_hash}), [])
        ## The oldest series does not follow a newer one
        older = "1.0-1a+gu7.1~26.10"
        self.assertEqual(self.plan("1.0-1", older, dict(uptodate, version=older),
                                   sources={"tenacious": "1.0-1a+gu7.5~27.04"}), [])

    def test_relation_bases(self):
        """RELATION_BASES in series/<series>.sh changes the base of the relations
        with a G Unity⁷ version for that series only, and a package without
        such a relation stops the build."""
        with open(os.path.join(self.tmp, "config.sh"), "a") as f:
            f.write("SERIES+=( tenacious )\nSERIES_VERSION[tenacious]=27.04\n")
        series_file = os.path.join(self.tmp, "packages", "foo", "series", "tenacious.sh")
        os.makedirs(os.path.dirname(series_file))
        with open(series_file, "w") as f:
            f.write("RELATION_BASES=(\n\t[eog]=50.4-1a\n)\n")
        control = os.path.join(self.tmp, "control")
        text = "Depends: eog (>= 50.3-1a+gu7) | eom,\n libeog (>= 1)\nBreaks: eog (<< 50.3-1a+gu7)\n"

        def edit(series):
            with open(control, "w") as f:
                f.write(text)
            result = subprocess.run(["bash", "-c", f"source scripts/lib.sh; load_package foo {series}; "
                                     "[[ ${#RELATION_BASES[@]} -eq 0 ]] || relation_bases control"],
                                    cwd=self.tmp, capture_output=True, text=True)
            with open(control) as f:
                return result.returncode, f.read()
        self.assertEqual(edit("stonking"), (0, text))
        self.assertEqual(edit("tenacious"), (0, text.replace("50.3-1a", "50.4-1a")))
        with open(series_file, "w") as f:
            f.write("RELATION_BASES=(\n\t[eom]=1a\n)\n")
        self.assertEqual(edit("tenacious")[0], 1)

    def test_series_patches(self):
        """A patch of the port in packages/<port>/series/<series>/ replaces the
        overlay patch of the same name and the one in patches/ for that series
        only, and only counts in the input hash of that series."""
        with open(os.path.join(self.tmp, "config.sh"), "a") as f:
            f.write("SERIES+=( tenacious )\nSERIES_VERSION[tenacious]=27.04\n")

        def load(series, command="input_hash overlay"):
            return subprocess.run(["bash", "-c", f"source scripts/lib.sh; load_package foo {series}; {command}"],
                                  cwd=self.tmp, capture_output=True, text=True)
        port = os.path.join(self.tmp, "packages", "foo")
        self.assertEqual(load("stonking", "port_patch a.patch").stdout, "")
        os.makedirs(os.path.join(port, "patches"))
        with open(os.path.join(port, "patches", "a.patch"), "w") as f:
            f.write("all series\n")
        before = {s: load(s).stdout for s in ("stonking", "tenacious")}
        os.makedirs(os.path.join(port, "series", "tenacious"))
        with open(os.path.join(port, "series", "tenacious", "a.patch"), "w") as f:
            f.write("tenacious\n")
        self.assertEqual(load("stonking").stdout, before["stonking"])
        self.assertNotEqual(load("tenacious").stdout, before["tenacious"])
        self.assertEqual(load("stonking", "port_patch a.patch").stdout, "packages/foo/patches/a.patch\n")
        self.assertEqual(load("tenacious", "port_patch a.patch").stdout,
                         "packages/foo/series/tenacious/a.patch\n")
        self.assertEqual(load("tenacious", "port_patch b.patch").stdout, "")
        ## A directory for a series that config.sh does not know stops the build
        os.makedirs(os.path.join(port, "series", "stoking"))
        result = load("tenacious")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("not a series of config.sh", result.stderr)


class AddReview(unittest.TestCase):
    def test_uptodate_drops_the_version_for_review_and_records_failed_builds(self):
        s = state(review={"unity": {"version": "1-1+gu7.3~26.10", "base": "1-1", "input": "old"}},
                  failed_builds={"hud": {"run_id": "1", "since": "2026-11-20T00:00:00Z"}})
        ## The jobs of a ppa.yml run of two series (BUILD_JOB, see WorkflowContract)
        jobs = {"jobs": [{"name": "ppa (stonking) / plan", "conclusion": "success"},
                         {"name": "ppa (stonking) / build (unity)", "conclusion": "success"},
                         {"name": "ppa (stonking) / build (hud)", "conclusion": "success"},
                         {"name": "ppa (stonking) / build (nux)", "conclusion": "failure"},
                         {"name": "ppa (tenacious) / build (hud)", "conclusion": "failure"}]}
        with tempfile.TemporaryDirectory() as tmp:
            directory = os.path.join(tmp, "unity")
            os.makedirs(directory)
            with open(os.path.join(directory, "result.env"), "w") as f:
                f.write("STATUS=uptodate\nPACKAGE=unity\nSOURCE=unity\nVERSION=1-1+gu7.2~26.10\nINPUT=new\n")
            args = argparse.Namespace(run_id="7", artifact_prefix="source-", dirs=[directory],
                                      planned=json.dumps(["unity", "hud", "nux"]), plan=None, uploaded=None)
            with mock.patch.object(approve, "find_issue", return_value=None), \
                    mock.patch.object(approve, "load_state", return_value=s), \
                    mock.patch.object(approve, "github", return_value=jobs), \
                    mock.patch.object(approve, "refresh"):
                approve.cmd_add_review(args)
        self.assertNotIn("unity", s["review"])
        self.assertEqual(s["uptodate"]["unity"], {"version": "1-1+gu7.2~26.10", "base": "1-1", "input": "new"})
        self.assertEqual(sorted(s["failed_builds"]), ["nux"])
        self.assertEqual(s["failed_builds"]["nux"]["run_id"], "7")


class RunCommand(unittest.TestCase):
    """The commands in the comments of the issue, and the reply also when a
    command or the update of the issue fails."""

    def run_text(self, text, **patches):
        calls = []
        handlers = {name: mock.MagicMock(side_effect=lambda *a, n=name: calls.append((n, a)) or [f"- {n}"])
                    for name in ("do_upload", "do_reject", "do_promote", "do_retry", "do_ported")}
        handlers.update(patches)
        with mock.patch.object(approve, "packages", return_value={"unity": {}}), \
                mock.patch.object(approve, "command_time", return_value="T"), \
                mock.patch.object(approve, "refresh", patches.get("refresh", mock.MagicMock())), \
                mock.patch.multiple(approve, **{n: h for n, h in handlers.items() if n != "refresh"}):
            return approve.run_command("issue", "state", text), calls

    def test_commands(self):
        pkgs = {"unity": {}}
        reply, calls = self.run_text("/upload unity zim=1-1+gu7.2~26.10\nThe rest of the comment.")
        self.assertEqual(calls, [("do_upload", ("issue", "state", ["unity", "zim=1-1+gu7.2~26.10"], pkgs, "T"))])
        self.assertTrue(reply.startswith("`/upload unity zim=1-1+gu7.2~26.10`\n\n- do_upload"))
        _, calls = self.run_text("/promote --dry-run nemo --force")
        self.assertEqual(calls, [("do_promote", ("state", ["nemo"], True, pkgs, True, "T"))])
        _, calls = self.run_text("/retry unity 1-1+gu7.2~26.10")
        self.assertEqual(calls, [("do_retry", ("unity", "1-1+gu7.2~26.10"))])
        _, calls = self.run_text("/ported all")
        self.assertEqual(calls, [("do_ported", ("state", ["all"]))])
        _, calls = self.run_text("/reject unity")
        self.assertEqual(calls, [("do_reject", ("state", ["unity"]))])
        for text in ("/reject", "/retry unity", "/ported", "/uplaod unity"):
            reply, calls = self.run_text(text)
            self.assertEqual(calls, [])
            self.assertIn("Unknown command", reply)
        self.assertIsNone(self.run_text("Thanks, looks good.")[0])

    def test_a_command_without_its_time_does_not_run(self):
        reply, calls = self.run_text("/upload", command_time=mock.MagicMock(side_effect=OSError("down")))
        self.assertEqual(calls, [])
        self.assertIn("The command failed: `OSError: down`", reply)

    def test_a_failure_is_in_the_reply(self):
        reply, _ = self.run_text("/reject unity", do_reject=mock.MagicMock(side_effect=ValueError("broken")),
                                 refresh=mock.MagicMock(side_effect=OSError("down")))
        self.assertIn("The command failed: `ValueError: broken`", reply)
        self.assertIn("Updating the issue failed: `OSError: down`", reply)


class WorkflowContract(unittest.TestCase):
    """approve.py reads the jobs and artifacts of a ppa.yml run by their names.
    A job without a name: key is named after its id and its matrix values, and
    the jobs of a called workflow after the caller: "ppa (stonking) / build
    (unity)". A second matrix key or a name: key would change the names."""

    @staticmethod
    def job(workflow, job_id):
        with open(os.path.join(ROOT, ".github", "workflows", workflow)) as f:
            match = re.search(rf"^  {job_id}:\n((?:    .*\n|\s*\n)*)", f.read(), re.M)
        return match.group(1) if match else ""

    def test_build_jobs_and_artifacts(self):
        caller, build = self.job("ppa.yml", "ppa"), self.job("ppa-series.yml", "build")
        self.assertIn("uses: ./.github/workflows/ppa-series.yml", caller)
        self.assertRegex(caller, r"\n      matrix:\n        series: [^\n]*\n(?!        \S)")
        self.assertRegex(build, r"\n      matrix:\n        package: [^\n]*\n(?!        \S)")
        for text in (caller, build):
            self.assertNotRegex(text, re.compile(r"^    name:", re.M))
        jobs = {"jobs": [{"name": "ppa (tenacious) / build (unity)", "conclusion": "failure"},
                         {"name": "ppa (stonking) / build (hud)", "conclusion": "failure"}]}
        with mock.patch.dict(approve.CONFIG, series="tenacious"), \
                mock.patch.object(approve, "github", return_value=jobs):
            self.assertEqual(approve.build_conclusions("1"), {"unity": "failure"})
        ## The artifacts of a series, which add-review records and /upload
        ##  downloads by name
        self.assertIn("name: source-${{ inputs.series }}-${{ matrix.package }}", build)
        upload = self.job("ppa-series.yml", "upload")
        self.assertIn('prefix=source-"$SERIES"-', upload)
        self.assertIn('add-review --run-id "$GITHUB_RUN_ID" --artifact-prefix "$prefix"', upload)

    def test_the_commands_with_a_time_can_read_their_run(self):
        """command_time reads the run of a command from workflow_dispatch, and
        /upload also the artifacts of the builds."""
        for job_id in ("command", "command-launchpad-api"):
            self.assertRegex(self.job("review.yml", job_id),
                             r"\n    permissions:\n(?:      \S.*\n)*      actions: read\n", job_id)

    def test_a_comment_of_the_owner_locks_the_issue_again(self):
        """The owner unlocks the issue to comment from GitHub Mobile. The lock
        job locks it again at once: outside the approve queue, where a command
        may wait for its approval, and without an environment."""
        job = self.job("review.yml", "lock")
        self.assertIn("github.event.comment.author_association == 'OWNER'", job)
        self.assertIn("!github.event.issue.locked", job)
        self.assertRegex(job, r"\n    permissions:\n      issues: write\n")
        self.assertNotIn("concurrency:", job)
        self.assertNotIn("environment:", job)
        self.assertIn('--method PUT "repos/$GITHUB_REPOSITORY/issues/$NUMBER/lock"', job)

    def test_the_install_jobs_of_the_main_ppa(self):
        """The issue subtracts the downloads of install.yml from the main PPA.
        It finds them as the jobs install (<series>, main), which the refresh
        job of review.yml may read."""
        job = self.job("install.yml", "install")
        self.assertRegex(job, r"\n      matrix:\n        series: [^\n]*\n        ppa: \[staging, main\]\n"
                              r"(?!        \S)")
        self.assertNotRegex(job, re.compile(r"^    name:", re.M))
        self.assertIn("tests/staging/install.sh ${{ matrix.ppa }} ${{ matrix.series }}", job)
        self.assertTrue(approve.INSTALL_JOB_RE.fullmatch("install (stonking, main)"))
        self.assertFalse(approve.INSTALL_JOB_RE.fullmatch("install (stonking, staging)"))
        self.assertRegex(self.job("review.yml", "refresh"),
                         r"\n    permissions:\n(?:      \S.*\n)*      actions: read\n")


class Promote(unittest.TestCase):
    pkgs = {"unity": {"source": "unity", "group": "desktop"},
            "g-unity7-meta": {"source": "g-unity7-meta", "group": "desktop"},
            "g-unity7-apt-pin": {"source": "g-unity7-apt-pin", "group": "desktop"},
            "firefox": {"source": "firefox", "group": "mozilla"},
            "hud": {"source": "hud", "group": ""}}

    @staticmethod
    def row(name, group, staging="1+gu7.2~26.10", main="", build="ok"):
        return {"source": name, "group": group, "staging": staging, "main": main, "state": build,
                "builds": [], "changes": "new package", "security": False}

    def rows(self):
        return {name: self.row(name, pkg["group"]) for name, pkg in self.pkgs.items()}

    def promote(self, table, current, names=(), force=False, dry_run=False, fail=(), pkgs=None,
                missing=(), failed_builds=None, before=None, stale=()):
        pkgs = pkgs or self.pkgs
        s = state(promote=table, failed_builds=failed_builds or {})
        sources = {p["source"]: {"version": "1+gu7.2~26.10"} for n, p in pkgs.items() if n not in missing}
        copied, waited = [], []
        self.waited = waited
        real_run = subprocess.run

        def run(cmd, *args, **kwargs):
            if not cmd[0].endswith("/lp_write.py"):
                return real_run(cmd, *args, **kwargs)
            if "wait" in cmd:
                waited.append([item.split("=")[0] for item in cmd[cmd.index("wait") + 1:cmd.index("--ppa")]])
                return subprocess.CompletedProcess(cmd, 0, stdout="".join(f"{source} Pending\n"
                                                                          for source in waited[-1]), stderr="")
            source = cmd[cmd.index("copy") + 1]
            copied.append(source)
            return subprocess.CompletedProcess(cmd, 1 if source in fail else 0, stdout="",
                                               stderr="copy error")
        with mock.patch.object(approve, "promote_rows", return_value=(current, list(stale))), \
                mock.patch.object(approve.lp, "ppa_sources", return_value=sources), \
                mock.patch.object(approve.subprocess, "run", side_effect=run):
            messages = approve.do_promote(s, list(names), force, pkgs, dry_run, before)
        return messages, copied

    def test_order(self):
        messages, copied = self.promote(self.rows(), self.rows())
        self.assertEqual(copied, ["unity", "g-unity7-apt-pin", "g-unity7-meta", "firefox", "hud"])
        self.assertEqual(len(messages), 5)
        self.assertIn("(Launchpad is publishing it)", messages[0])
        ## One wait for each wave: the ports, the own packages, the metapackage
        self.assertEqual(self.waited, [["unity"], ["g-unity7-apt-pin"], ["g-unity7-meta"], ["firefox"], ["hud"]])

    def test_nothing_waits(self):
        """Without names and with an empty table, the reply says so, without
        asking Launchpad. A given name gets its own line."""
        with mock.patch.object(approve, "promote_rows") as rows:
            for dry_run in (False, True):
                self.assertEqual(approve.do_promote(state(promote={}), [], False, self.pkgs, dry_run),
                                 ["- Nothing waits for promotion."])
        rows.assert_not_called()
        messages, copied = self.promote({}, {}, names=["hud"])
        self.assertEqual(messages, ["- `hud`: not waiting for promotion."])
        self.assertEqual(copied, [])

    def test_member_new_in_staging_stops_its_group_and_the_mozilla_group(self):
        current = self.rows()
        current["g-unity7-settings"] = self.row("g-unity7-settings", "desktop")
        messages, copied = self.promote(self.rows(), current)
        self.assertEqual(copied, ["hud"])
        self.assertIn("group `desktop` is incomplete (g-unity7-settings)", messages[0])
        self.assertTrue(any("`firefox`: needs `g-unity7-apt-pin`" in m for m in messages))
        ## The reply says why, once, although the table does not show the member
        self.assertEqual([m for m in messages if m.startswith("- `g-unity7-settings`")],
                         ["- `g-unity7-settings`: new in staging since the last update of the issue. "
                          "Check it and give the command again."])

    def test_force_leaves_out_a_member_new_in_staging_and_says_so(self):
        current = self.rows()
        current["g-unity7-settings"] = self.row("g-unity7-settings", "desktop")
        messages, copied = self.promote(self.rows(), current, force=True)
        self.assertNotIn("g-unity7-settings", copied)
        self.assertIn("unity", copied)
        self.assertIn("- `g-unity7-settings`: new in staging since the last update of the issue. "
                      "Check it and give the command again.", messages)

    def test_changed_staging_version(self):
        table = self.rows()
        table["unity"] = self.row("unity", "desktop", staging="1+gu7.1~26.10")
        messages, copied = self.promote(table, self.rows(), names=["unity"])
        self.assertEqual(copied, [])
        self.assertIn("staging now has `1+gu7.2~26.10` instead of `1+gu7.1~26.10`", messages[0])

    def test_failed_copy_stops_the_group_and_the_packages_that_need_it(self):
        messages, copied = self.promote(self.rows(), self.rows(), fail=["unity"])
        self.assertEqual(copied, ["unity", "hud"])
        self.assertTrue(any("`g-unity7-meta`: not copied, because a copy in group `desktop` failed" in m
                            for m in messages))
        self.assertTrue(any("`firefox`: not copied, because `g-unity7-apt-pin` was not copied" in m
                            for m in messages))

    def test_dry_run(self):
        messages, copied = self.promote(self.rows(), self.rows(), dry_run=True)
        self.assertEqual(copied, [])
        self.assertIn("`unity` `1+gu7.2~26.10` would be copied", messages[0])

    def test_a_needed_package_is_copied_first_in_its_group(self):
        pkgs = dict(self.pkgs, **{"gtk+3.0": {"source": "gtk+3.0", "group": "mozilla"}})
        rows = {name: self.row(name, pkg["group"]) for name, pkg in pkgs.items()}
        messages, copied = self.promote(rows, rows, pkgs=pkgs)
        self.assertEqual(copied, ["unity", "g-unity7-apt-pin", "g-unity7-meta", "gtk+3.0", "firefox", "hud"])
        self.assertEqual(self.waited[3:5], [["gtk+3.0"], ["firefox"]])

    def test_the_ports_of_a_group_are_one_wave(self):
        pkgs = dict(self.pkgs, nemo={"source": "nemo", "group": "desktop"})
        rows = {name: self.row(name, pkg["group"]) for name, pkg in pkgs.items()}
        messages, copied = self.promote(rows, rows, pkgs=pkgs)
        self.assertEqual(self.waited[0], ["nemo", "unity"])

    def test_a_failed_build_or_a_member_in_neither_ppa_stops_its_group(self):
        messages, copied = self.promote(self.rows(), self.rows(),
                                        failed_builds={"unity": {"run_id": "1", "since": "2026-11-24T00:00:00Z"}})
        self.assertNotIn("g-unity7-meta", copied)
        self.assertIn("group `desktop` is incomplete (unity (its last build failed))", messages[0])
        pkgs = dict(self.pkgs, **{"new-port": {"source": "new-port", "group": "desktop"}})
        messages, copied = self.promote(self.rows(), self.rows(), pkgs=pkgs, missing=["new-port"])
        self.assertEqual(copied, ["hud"])
        self.assertIn("new-port (in neither PPA)", messages[0])

    def test_a_row_shown_after_the_command(self):
        table = self.rows()
        table["hud"] = dict(table["hud"], shown="2026-11-24T12:00:00Z")
        messages, copied = self.promote(table, self.rows(), names=["hud"], before="2026-11-24T11:00:00Z")
        self.assertEqual(copied, [])
        self.assertIn("the table showed this version only after the command", messages[0])
        messages, copied = self.promote(table, self.rows(), names=["hud"], before="2026-11-24T13:00:00Z")
        self.assertEqual(copied, ["hud"])

    def test_a_package_without_an_answer_stops_the_command(self):
        messages, copied = self.promote(self.rows(), self.rows(), stale=["unity"])
        self.assertEqual(copied, [])
        self.assertEqual(messages, ["- Launchpad did not answer for `unity`. Nothing was copied. "
                                    "Give the command again."])

    def test_the_rows_of_the_table_need_no_queries(self):
        listings = {"c4pp4/g-unity7-staging": {p["source"]: {"version": "1+gu7.2~26.10"}
                                               for p in self.pkgs.values()},
                    "c4pp4/g-unity7": {}}
        with mock.patch.object(lp, "ppa_sources", side_effect=lambda ppa, series: listings[ppa]), \
                mock.patch.object(lp, "build_state_of", side_effect=AssertionError("no query")), \
                mock.patch.object(lp, "changelog_data", side_effect=AssertionError("no query")):
            messages = approve.do_promote(state(promote=self.rows()), [], False, self.pkgs, dry_run=True)
        self.assertEqual(len(messages), 5)
        self.assertTrue(all("would be copied" in m for m in messages))


class StateFormat(unittest.TestCase):
    def test_round_trip(self):
        s = state(review={"unity": {"version": "1+gu7.2~26.10", "base": "1", "input": "abc", "run_id": "1",
                                    "reason": "new package", "artifact": "source-unity"}})
        body = approve.render(s)
        self.assertEqual(approve.load_state({"number": 1, "body": body}), s)
        self.assertEqual(s["version"], approve.STATE_VERSION)

    def test_compressed_and_plain_json(self):
        s = state(review={"unity": {"version": "1+gu7.2~26.10", "base": "1", "input": "abc", "run_id": "1",
                                    "reason": "a text with --> in it", "artifact": "source-unity"}})
        body = approve.render(s)
        lines = approve.STATE_RE.search(body).group(1).split("\n")
        self.assertNotIn("-->", "".join(lines))
        self.assertTrue(all(len(line) <= 76 for line in lines))
        ## Format 1, the plain JSON of the earlier approve.py, and both formats
        ##  with the line ends of an edit in the browser
        old = f"<!-- g-unity7-state\n{json.dumps(dict(s, version=1), indent=1, ensure_ascii=False)}\n-->\n\nText"
        for b in (body, old, body.replace("\n", "\r\n"), old.replace("\n", "\r\n")):
            self.assertEqual(approve.load_state({"number": 1, "body": b}), s)

    def test_a_state_that_cannot_be_read_stops(self):
        ## Truncated gzip, no gzip, invalid deflate data, invalid base64, invalid JSON
        for text in ("H4sIAAAAAAAC/wMA", "AAAA", "H4sIAAAAAAAC//8=", "H4sIx", "{not json"):
            with self.subTest(text=text), self.assertRaises(SystemExit):
                approve.load_state({"number": 1, "body": f"<!-- g-unity7-state\n{text}\n-->"})


class BodySize(unittest.TestCase):
    """GitHub refuses an issue body of more than 65536 characters. Above
    BODY_MAX, save() shortens the texts of the Reason and Changes columns, then
    leaves out the last lines. The state stays whole."""
    LONG = "updated: " + ", ".join(f"a-patch-with-a-long-name-{i}.patch" for i in range(8))

    def big_state(self):
        names = [f"port{i:02}" for i in range(20)]
        version = {"version": "1-1a+gu7.2~26.10", "base": "1-1a", "input": "1e" * 16}
        return state(
            review={n: dict(version, source=n, fingerprint="0f" * 16, run_id="123", artifact=f"source-{n}",
                            reason=self.LONG, added="2026-12-01T00:00:00Z") for n in names},
            promote={n: {"source": n, "group": "", "staging": "1-1a+gu7.2~26.10", "main": "1-1a+gu7.1~26.10",
                         "state": "ok", "builds": [], "changes": self.LONG, "security": False, "shown": ""}
                     for n in names},
            drift={n: {"value": "c" * 40, "text": f"[1 file since `abcdef0`](https://example.org): `{n}`"}
                   for n in names})

    def saved_body(self, s, size):
        """Return the body that save() writes with BODY_MAX size."""
        bodies = []

        def github(method, path, data=None, raw=False):
            bodies.append(data["body"])
            return {"number": 1}
        issue = {"number": 1, "labels": [{"name": "approve"}, {"name": "series:stonking"}]}
        with mock.patch.object(approve, "BODY_MAX", size), \
                mock.patch.object(approve, "github", side_effect=github), \
                mock.patch.dict(approve.CONFIG, {"series": "stonking", "version": "26.10"}), \
                mock.patch("sys.stdout", new_callable=io.StringIO):
            approve.save(issue, s)
        self.assertEqual(len(bodies), 1)
        self.assertLessEqual(len(bodies[0]), size)
        self.assertEqual(approve.load_state({"number": 1, "body": bodies[0]}), s)
        return bodies[0]

    def test_a_body_within_the_limit_stays(self):
        s = self.big_state()
        full = approve.render(s)
        self.assertEqual(self.saved_body(s, len(full)), full)

    def test_long_texts_are_shortened(self):
        s = self.big_state()
        short = approve.render(s, short=True)
        self.assertLess(len(short), len(approve.render(s)))
        body = self.saved_body(s, len(short))
        self.assertEqual(body, short)
        self.assertIn("**Shortened:**", body)
        self.assertNotIn(self.LONG, body)
        self.assertIn("| updated: a-patch-with-a-long-name-0.patch, a-patch-with-a-long-name-1.patch, … |", body)
        self.assertEqual(approve.shorten("added: a; updated: b", 12), "added: a; …")
        self.assertEqual(approve.shorten("rebuild", 3), "reb …")

    def test_then_the_last_lines_are_left_out(self):
        s = self.big_state()
        body = self.saved_body(s, len(approve.render(s, short=True)) // 2)
        self.assertIn("**Shortened:**", body)
        self.assertTrue(body.endswith("The comments announce each new item."))
        self.assertNotIn("## Overlay and archive changes to check", body)

    def test_an_open_code_block_and_details_are_closed(self):
        lines = ["<!-- g-unity7-state", "X", "-->", "", "<details><summary>Test</summary>", "", "```sh",
                 "first", "second", "```", "</details>", "", "The end."]
        body = "\n".join(lines)
        inside = False
        ## Every cut after the state
        for size in range(len(body) + 200):
            with mock.patch.object(approve, "BODY_MAX", size):
                try:
                    out = approve.cut_body(body)
                except SystemExit:
                    continue
            self.assertLessEqual(len(out), size)
            self.assertEqual(out.split("\n")[:3], lines[:3])
            self.assertEqual(out.count("<details>"), out.count("</details>"))
            self.assertEqual(sum(line.startswith("```") for line in out.split("\n")) % 2, 0)
            self.assertTrue(out.endswith("The comments announce each new item."))
            inside |= "first" in out and "second" not in out
        self.assertTrue(inside)

    def test_a_state_longer_than_the_limit_stops(self):
        s = self.big_state()
        with self.assertRaises(SystemExit):
            self.saved_body(s, len(approve.encode_state(s)))


class PromoteRows(unittest.TestCase):
    def test_kept_row_takes_the_group_of_package_sh(self):
        old = {"nemo-engrampa": {"source": "nemo-engrampa", "group": "", "staging": "6.6.0-1+gu7.1~26.10",
                                 "main": "", "state": "ok", "builds": [], "changes": "new package",
                                 "security": False}}
        pkgs = {"nemo-engrampa": {"source": "nemo-engrampa", "group": "desktop"}}
        listings = {"c4pp4/g-unity7-staging": {"nemo-engrampa": {"version": "6.6.0-1+gu7.1~26.10"}},
                    "c4pp4/g-unity7": {}}
        with mock.patch.object(lp, "ppa_sources", side_effect=lambda ppa, series: listings[ppa]), \
                mock.patch.object(lp, "build_state_of", side_effect=AssertionError("no query")), \
                mock.patch.object(lp, "changelog_data", side_effect=AssertionError("no query")):
            rows, stale = approve.promote_rows(pkgs, old)
        self.assertEqual(rows["nemo-engrampa"]["group"], "desktop")
        self.assertEqual(old["nemo-engrampa"]["group"], "")
        self.assertEqual(stale, [])


class PpaMaxN(unittest.TestCase):
    def test_in_any_series_or_in_one(self):
        """N in any series, or only in the versions for one series version,
        which a newer series uses so that it can take the N of an older one."""
        entries = [{"source_package_version": v} for v in
                   ("1.0-1a+gu7.3~26.10", "1.0-1a+gu7.7~27.04", "1.0-2a+gu7.9~26.10", "1.0-1a+gu7.8")]
        with mock.patch.object(lp, "collection", return_value=entries), \
                mock.patch.object(lp, "ppa_archive", return_value="archive"):
            self.assertEqual(lp.ppa_max_n("foo", "c4pp4/x", "1.0-1a", "gu7"), 7)
            self.assertEqual(lp.ppa_max_n("foo", "c4pp4/x", "1.0-1a", "gu7", "26.10"), 3)
            self.assertEqual(lp.ppa_max_n("foo", "c4pp4/x", "1.0-1a", "gu7", "27.04"), 7)
            self.assertEqual(lp.ppa_max_n("foo", "c4pp4/x", "1.0-1a", "gu7", "27.10"), 0)


class DebianVersion(unittest.TestCase):
    def test_prerelease_left_out(self):
        madison = [{"thunderbird": {"experimental": {"1:132.0~b6-1": {}, "1:131.0-1": {}}}}]
        with mock.patch.object(lp, "get", return_value=madison):
            self.assertEqual(lp.debian_version("thunderbird", ["experimental"]),
                             ("1:131.0-1", "experimental"))


class RelationBases(unittest.TestCase):
    """scripts/relation-bases.py: the relations with a G Unity⁷ version and the
    current bases of their ports."""

    def setUp(self):
        spec = importlib.util.spec_from_file_location("relation_bases",
                                                      os.path.join(ROOT, "scripts", "relation-bases.py"))
        self.rb = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.rb)
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        os.makedirs(os.path.join(self.tmp, "local", "g-unity7-meta", "debian"))
        os.makedirs(os.path.join(self.tmp, "packages", "hud"))
        with open(os.path.join(self.tmp, "local", "g-unity7-meta", "debian", "control"), "w") as f:
            f.write("Depends: eog (>= 50.3-1a+gu7),\n unity (>= 7.7.1-0ubuntu4+gu7) | ubuntu-desktop,\n"
                    " g-unity7-apt-pin (>= 1+gu7.2~),\nBreaks: eog (<< 50.3-1a+gu7)\n")
        with open(os.path.join(self.tmp, "packages", "hud", "package.sh"), "w") as f:
            f.write('## the relations (>= ...+gu7) of the ports\n'
                    'sed -i -e "s/^\\( *\\)libdee-qt5-dev,$/\\1libdee-qt6-dev (>= 3.3-0ubuntu9+gu7),/" x\n')

    def test_relations(self):
        meta = self.rb.relations(os.path.join(self.tmp, "local", "g-unity7-meta"), "gu7")
        self.assertEqual(meta, {"eog": {"50.3-1a"}, "unity": {"7.7.1-0ubuntu4"}})
        hud = self.rb.relations(os.path.join(self.tmp, "packages", "hud"), "gu7")
        self.assertEqual(hud, {"libdee-qt6-dev": {"3.3-0ubuntu9"}})

    def test_outdated(self):
        pkgs = {"g-unity7-meta": {"source": "g-unity7-meta", "local": True},
                "hud": {"source": "hud", "local": False},
                "eog": {"source": "eog", "ubuntu_src": "eog", "local": False},
                "unity": {"source": "unity", "ubuntu_src": "unity", "local": False},
                "dee-qt6": {"source": "dee-qt6", "ubuntu_src": "dee-qt", "local": False, "derived": True}}
        binaries = {"eog": "eog", "unity": "unity", "libdee-qt6-dev": "dee-qt6"}
        staging = {"unity": {"version": "7.7.1-0ubuntu5+gu7.2~27.04"}}
        versions = {"eog": ("50.4-1", "Release"), "dee-qt": ("3.3-0ubuntu9", "Release")}
        with mock.patch.object(self.rb, "REPO_ROOT", self.tmp), \
                mock.patch.object(lp, "ubuntu_version", side_effect=lambda source, series: versions[source]):
            result, notes = self.rb.outdated("tenacious", pkgs, "gu7", binaries, staging,
                                             bases_of=lambda name, series: {}, mark=lambda v: "a")
            self.assertEqual([r[:4] for r in result], [("g-unity7-meta", "eog", "50.3-1a", "50.4-1a"),
                                                       ("g-unity7-meta", "unity", "7.7.1-0ubuntu4", "7.7.1-0ubuntu5"),
                                                       ("hud", "libdee-qt6-dev", "3.3-0ubuntu9", "3.3-0ubuntu9a")])
            self.assertIn("staging tenacious", result[1][4])
            self.assertIn("derived source", result[2][4])
            ## RELATION_BASES of the series file
            result, _ = self.rb.outdated("tenacious", pkgs, "gu7", binaries, staging,
                                         bases_of=lambda name, series: {"eog": "50.4-1a"} if name == "g-unity7-meta"
                                         else {}, mark=lambda v: "a")
            self.assertNotIn("eog", [r[1] for r in result])
            ## A binary package that no port in staging has
            result, notes = self.rb.outdated("tenacious", pkgs, "gu7", {}, staging,
                                             bases_of=lambda name, series: {}, mark=lambda v: "a")
            self.assertEqual(result, [])
            self.assertIn("g-unity7-meta: eog is not a binary package of a port in staging", notes)


class FirstVersionOfASeries(unittest.TestCase):
    """The issue of a new series shows what differs from the staging version
    of another series, which the owner has reviewed. build-source.sh asks for no
    review with the same fingerprint, so it is in the issue only with
    STAGING_FROZEN."""
    BASE = "STATUS=built\nPACKAGE=unity\nSOURCE=unity\nVERSION=1-1a+gu7.3~27.04\nBASE=1-1\nINPUT=i\n"

    def setUp(self):
        self.others = {"stonking": {"version": "1-1a+gu7.3~26.10", "fingerprint": "f1",
                                    "patches": {"a.patch": "1", "b.patch": "2"}}}

    def reason(self, result, patches):
        s = state()
        with tempfile.TemporaryDirectory() as tmp:
            directory = os.path.join(tmp, "unity")
            os.makedirs(directory)
            with open(os.path.join(directory, "result.env"), "w") as f:
                f.write(self.BASE + result)
            with open(os.path.join(directory, "patches.txt"), "w") as f:
                f.write("".join(f"{name} {value}\n" for name, value in patches.items()))
            args = argparse.Namespace(run_id="7", artifact_prefix="source-tenacious-", dirs=[directory],
                                      planned=None, plan=None, uploaded=None)
            with mock.patch.dict(approve.CONFIG, series="tenacious", all_series=["stonking", "tenacious"]), \
                    mock.patch.object(approve, "find_issue", return_value=None), \
                    mock.patch.object(approve, "load_state", return_value=s), \
                    mock.patch.object(lp, "ppa_latest", side_effect=lambda source, ppa, series:
                                      self.others.get(series, {})), \
                    mock.patch.object(approve, "refresh"):
                approve.cmd_add_review(args)
        return s["review"]["unity"]["reason"]

    def test_reasons(self):
        against = "new in tenacious, against `1-1a+gu7.3~26.10` of stonking: "
        self.assertEqual(self.reason("FINGERPRINT=f2\nNEEDS_REVIEW=1\n", {"a.patch": "1", "b.patch": "3"}),
                         against + "updated: b.patch")
        self.assertEqual(self.reason("FINGERPRINT=f2\nNEEDS_REVIEW=1\n", {"a.patch": "1", "b.patch": "2"}),
                         against + "change outside the patches")
        self.assertEqual(self.reason("FINGERPRINT=f1\nNEEDS_REVIEW=\n", {"a.patch": "1", "b.patch": "2"}),
                         against + "the same patches; staging is frozen")
        self.others.clear()
        self.assertEqual(self.reason("FINGERPRINT=f2\nNEEDS_REVIEW=1\n", {}), "new package")


class AddReviewPlan(unittest.TestCase):
    def test_plan_errors_and_uploaded_versions(self):
        s = state(plan_errors={"hud": {"run_id": "1", "since": "2026-11-20T00:00:00Z", "error": "old"},
                               "nux": {"run_id": "1", "since": "2026-11-20T00:00:00Z", "error": "old"}})
        with tempfile.TemporaryDirectory() as tmp:
            directory = os.path.join(tmp, "eog")
            os.makedirs(directory)
            with open(os.path.join(directory, "result.env"), "w") as f:
                f.write("STATUS=built\nPACKAGE=eog\nSOURCE=eog\nVERSION=50.3-1a+gu7.1~26.10\nBASE=50.3-1\n"
                        "INPUT=i\n")
            args = argparse.Namespace(run_id="7", artifact_prefix="source-", dirs=[], planned=None,
                                      plan=json.dumps({"checked": ["hud"], "errors": {"nux": "new", "zim": "e"}}),
                                      uploaded=[directory])
            calls = []
            with mock.patch.object(approve, "find_issue", return_value=None), \
                    mock.patch.object(approve, "load_state", return_value=s), \
                    mock.patch.object(approve, "wait_for_staging",
                                      side_effect=lambda uploaded: calls.append(("wait", uploaded)) or ["eog"]), \
                    mock.patch.object(approve, "refresh", side_effect=lambda *a: calls.append(("refresh",))), \
                    mock.patch("sys.stderr", new=io.StringIO()) as stderr:
                approve.cmd_add_review(args)
        self.assertEqual(sorted(s["plan_errors"]), ["nux", "zim"])
        self.assertEqual(s["plan_errors"]["nux"], {"run_id": "7", "since": "2026-11-20T00:00:00Z", "error": "new"})
        self.assertEqual(s["uptodate"]["eog"], {"version": "50.3-1a+gu7.1~26.10", "base": "50.3-1", "input": "i"})
        ## The issue is updated when staging lists the uploaded version, or after the wait
        self.assertEqual(calls, [("wait", {"eog": ("eog", "50.3-1a+gu7.1~26.10")}), ("refresh",)])
        self.assertIn("::warning::eog: staging does not list 50.3-1a+gu7.1~26.10 yet", stderr.getvalue())

    def test_a_failed_build_goes_when_the_package_is_up_to_date(self):
        """After the change that broke the build is reverted, plan.sh finds the
        package up to date and does not build it: its group is complete again."""
        s = state(failed_builds={"hud": {"run_id": "1", "since": "2026-11-20T00:00:00Z"},
                                 "nux": {"run_id": "1", "since": "2026-11-20T00:00:00Z"}})
        args = argparse.Namespace(run_id="7", artifact_prefix="source-", dirs=[], planned=json.dumps(["nux"]),
                                  plan=json.dumps({"checked": ["hud", "nux"], "errors": {}}), uploaded=[])
        with mock.patch.object(approve, "find_issue", return_value=None), \
                mock.patch.object(approve, "load_state", return_value=s), \
                mock.patch.object(approve, "build_conclusions", return_value={"nux": "failure"}), \
                mock.patch.object(approve, "refresh"):
            approve.cmd_add_review(args)
        self.assertEqual(sorted(s["failed_builds"]), ["nux"])

    def test_a_launchpad_error_keeps_the_record_of_the_run(self):
        s = state()
        with tempfile.TemporaryDirectory() as tmp:
            directory = os.path.join(tmp, "eog")
            os.makedirs(directory)
            with open(os.path.join(directory, "result.env"), "w") as f:
                f.write("STATUS=built\nPACKAGE=eog\nSOURCE=eog\nVERSION=50.3-1a+gu7.2~26.10\nBASE=50.3-1\n"
                        "FINGERPRINT=f\nINPUT=i\nNEEDS_REVIEW=1\n")
            with open(os.path.join(directory, "patches.txt"), "w") as f:
                f.write("a.patch 123\n")
            args = argparse.Namespace(run_id="7", artifact_prefix="source-", dirs=[directory],
                                      planned=json.dumps(["eog", "hud"]),
                                      plan=json.dumps({"checked": ["eog", "hud"], "errors": {"zim": "e"}}),
                                      uploaded=[])
            with mock.patch.object(approve, "find_issue", return_value=None), \
                    mock.patch.object(approve, "load_state", return_value=s), \
                    mock.patch.object(approve, "build_conclusions", return_value={"eog": "success", "hud": "failure"}), \
                    mock.patch.object(approve.lp, "ppa_latest", side_effect=RuntimeError("503")), \
                    mock.patch.object(approve, "refresh"), \
                    mock.patch("sys.stderr", new=io.StringIO()):
                approve.cmd_add_review(args)
        self.assertEqual(s["review"]["eog"]["version"], "50.3-1a+gu7.2~26.10")
        self.assertIn("Launchpad error", s["review"]["eog"]["reason"])
        self.assertEqual(sorted(s["failed_builds"]), ["hud"])
        self.assertEqual(sorted(s["plan_errors"]), ["zim"])


class Notices(unittest.TestCase):
    def test_the_first_refresh_records_the_items_without_a_comment(self):
        s = state(drift={"unity": {"value": "h", "text": "t"}},
                  review={"hud": {"version": "1+gu7.1~26.10"}})
        with mock.patch.object(approve, "comment") as comment:
            approve.notify_new({"number": 1}, s)
        comment.assert_called_once()
        self.assertIn("`hud` `1+gu7.1~26.10` for review", comment.call_args[0][1])
        s["failed_builds"] = {"nux": {"run_id": "3", "since": "2026-11-24T00:00:00Z"}}
        with mock.patch.object(approve, "comment") as comment:
            approve.notify_new({"number": 1}, s)
        comment.assert_called_once()
        self.assertIn("`nux`: the build in `ppa.yml` failed", comment.call_args[0][1])
        with mock.patch.object(approve, "comment") as comment:
            approve.notify_new({"number": 1}, s)
        comment.assert_not_called()

    def test_an_overlay_item_comes_again_with_a_new_change_of_its_files(self):
        """A new overlay commit that does not change the files of an item does
        not announce it again, a commit that changes them does."""
        s = state(drift={"unity": {"value": "h1", "text": "t", "last_change": "c1"},
                         "ubuntu-unity-meta": {"value": "0.31", "text": "t"}},
                  checks_seen=True)
        with mock.patch.object(approve, "comment") as comment:
            approve.notify_new({"number": 1}, s)
        self.assertIn("`unity`", comment.call_args[0][1])
        self.assertIn("`ubuntu-unity-meta`", comment.call_args[0][1])
        s["drift"]["unity"]["value"] = "h2"
        with mock.patch.object(approve, "comment") as comment:
            approve.notify_new({"number": 1}, s)
        comment.assert_not_called()
        s["drift"]["unity"].update(value="h3", last_change="c3")
        with mock.patch.object(approve, "comment") as comment:
            approve.notify_new({"number": 1}, s)
        comment.assert_called_once()
        self.assertIn("`unity`", comment.call_args[0][1])
        self.assertNotIn("`ubuntu-unity-meta`", comment.call_args[0][1])


class Refresh(unittest.TestCase):
    def test_a_failed_check_does_not_stop_the_other(self):
        s = state()
        with mock.patch.object(approve, "promote_rows", return_value=({}, [])), \
                mock.patch.object(lp, "foreign_sources", return_value=[]), \
                mock.patch.object(approve, "check_drift", side_effect=subprocess.CalledProcessError(1, "git")), \
                mock.patch.object(approve, "check_behind") as behind, \
                mock.patch.object(approve, "last_commit_time", return_value=None), \
                mock.patch.object(approve, "save", return_value=None), \
                mock.patch.object(approve, "notify_new"), \
                mock.patch.object(approve, "retire_dropped"):
            approve.refresh(None, s, {"unity": {"source": "unity"}})
        behind.assert_called_once()
        self.assertEqual(s["drift_checked"], "")

    def test_check_runs_the_daily_checks_now(self):
        """The checks run once a day, or at once with check, which review.yml
        with the input check passes as --check."""
        for check, calls in ((False, 0), (True, 1)):
            s = state(drift_checked=approve.utc_now())
            with mock.patch.object(approve, "promote_rows", return_value=({}, [])), \
                    mock.patch.object(lp, "foreign_sources", return_value=[]), \
                    mock.patch.object(approve, "check_drift") as drift, \
                    mock.patch.object(approve, "check_behind") as behind, \
                    mock.patch.object(approve, "last_commit_time", return_value=None), \
                    mock.patch.object(approve, "save", return_value=None), \
                    mock.patch.object(approve, "notify_new"), \
                    mock.patch.object(approve, "retire_dropped") as retire:
                approve.refresh(None, s, {"unity": {"source": "unity"}}, check=check)
            self.assertEqual((drift.call_count, behind.call_count, retire.call_count), (calls, calls, calls))
        refresh = WorkflowContract.job("review.yml", "refresh")
        self.assertIn("CHECK: ${{ inputs.check && '--check' || '' }}", refresh)
        self.assertIn('scripts/approve.py --series "$SERIES" refresh $CHECK', refresh)
        with mock.patch.object(sys, "argv", ["approve.py", "refresh", "--check"]), \
                mock.patch.object(approve, "cmd_refresh") as cmd:
            approve.main()
        self.assertTrue(cmd.call_args[0][0].check)

    def test_only_the_first_series_retires_the_dropped_series(self):
        for series, calls in (("stonking", 1), ("tenacious", 0)):
            with mock.patch.dict(approve.CONFIG, series=series, all_series=["stonking", "tenacious"]), \
                    mock.patch.object(approve, "promote_rows", return_value=({}, [])), \
                    mock.patch.object(lp, "foreign_sources", return_value=[]), \
                    mock.patch.object(approve, "check_drift"), \
                    mock.patch.object(approve, "check_behind"), \
                    mock.patch.object(approve, "last_commit_time", return_value=None), \
                    mock.patch.object(approve, "save", return_value=None), \
                    mock.patch.object(approve, "notify_new"), \
                    mock.patch.object(approve, "retire_dropped") as retire:
                approve.refresh(None, state(), {"unity": {"source": "unity"}})
            self.assertEqual(retire.call_count, calls)


class Downloads(unittest.TestCase):
    """The downloads of g-unity7-desktop from the main PPA, the last section of
    the issue."""

    @staticmethod
    def refresh(s, **kwargs):
        with mock.patch.object(approve, "promote_rows", return_value=({}, [])), \
                mock.patch.object(lp, "foreign_sources", return_value=[]), \
                mock.patch.object(approve, "check_drift"), \
                mock.patch.object(approve, "check_behind"), \
                mock.patch.object(approve, "last_commit_time", return_value=None), \
                mock.patch.object(approve, "save", return_value=None), \
                mock.patch.object(approve, "notify_new"), \
                mock.patch.object(approve, "retire_dropped"):
            approve.refresh(None, s, {"unity": {"source": "unity"}}, **kwargs)

    def test_download_counts_of_the_last_versions(self):
        entries = [
            {"binary_package_version": "1+gu7.33~26.10", "self_link": "pub/33",
             "date_published": "2026-12-01T14:01:23.123456+00:00"},
            ## Published again: the first publication counts
            {"binary_package_version": "1+gu7.33~26.10", "self_link": "pub/33-again",
             "date_published": "2026-12-08T10:00:00.000001+00:00"},
            {"binary_package_version": "1+gu7.32~26.10", "self_link": "pub/32",
             "date_published": "2026-11-20T09:00:00.5+00:00"},
            {"binary_package_version": "1+gu7.31~26.10", "self_link": "pub/31",
             "date_published": "2026-11-10T09:00:00+00:00"},
            {"binary_package_version": "1+gu7.30~26.10", "self_link": "pub/30",
             "date_published": "2026-11-01T09:00:00+00:00"},
            ## Not published yet
            {"binary_package_version": "1+gu7.34~26.10", "self_link": "pub/34", "date_published": None},
        ]
        daily = {"pub/33": {"2026-12-01": 2}, "pub/32": {}, "pub/31": {"2026-11-11": 1}}
        with mock.patch.object(lp, "collection", return_value=iter(entries)) as collection, \
                mock.patch.object(lp, "get", side_effect=lambda link, params: daily[link]) as get:
            found = lp.download_counts("c4pp4/g-unity7", "g-unity7-desktop", "stonking", 3)
        self.assertEqual(found, [
            {"version": "1+gu7.33~26.10", "published": "2026-12-01T14:01:23Z", "daily": {"2026-12-01": 2}},
            {"version": "1+gu7.32~26.10", "published": "2026-11-20T09:00:00Z", "daily": {}},
            {"version": "1+gu7.31~26.10", "published": "2026-11-10T09:00:00Z", "daily": {"2026-11-11": 1}}])
        archive, params = collection.call_args.args
        self.assertEqual(archive, "https://api.launchpad.net/devel/~c4pp4/+archive/ubuntu/g-unity7")
        self.assertEqual((params["binary_name"], params["exact_match"], params["distro_arch_series"]),
                         ("g-unity7-desktop", "true", "https://api.launchpad.net/devel/ubuntu/stonking/amd64"))
        self.assertEqual(get.call_args.args[1], {"ws.op": "getDailyDownloadTotals"})

    def test_install_jobs(self):
        runs = {"workflow_runs": [{"id": 1}, {"id": 2}]}
        jobs = {1: [{"name": "install (main)", "conclusion": "success", "started_at": "2026-12-01T10:00:00Z"},
                    ## A failed job is left out
                    {"name": "install (main)", "conclusion": "failure", "started_at": "2026-12-01T14:03:56Z"},
                    ## Before the series matrix: the job of the first series
                    {"name": "install (main)", "conclusion": "success", "started_at": "2026-12-01T15:16:08Z"},
                    {"name": "install (staging)", "conclusion": "success", "started_at": "2026-12-01T15:16:31Z"}],
                2: [{"name": "series", "conclusion": "success", "started_at": "2026-12-02T01:19:19Z"},
                    {"name": "install (stonking, staging)", "conclusion": "success",
                     "started_at": "2026-12-02T01:19:30Z"},
                    {"name": "install (stonking, main)", "conclusion": "success",
                     "started_at": "2026-12-02T01:19:31Z"},
                    {"name": "install (tenacious, main)", "conclusion": "success",
                     "started_at": "2026-12-02T01:19:32Z"}]}
        paths = []

        def github(method, path, data=None, raw=False):
            paths.append(path)
            if "/actions/workflows/" in path:
                return runs
            return {"jobs": jobs[int(re.search(r"/runs/(\d+)/", path).group(1))]}

        for series, found in (("stonking", ["2026-12-01T15:16:08Z", "2026-12-02T01:19:31Z"]),
                              ("tenacious", ["2026-12-02T01:19:32Z"])):
            paths.clear()
            with mock.patch.dict(approve.CONFIG, series=series, all_series=["stonking", "tenacious"]), \
                    mock.patch.object(approve, "github", side_effect=github):
                self.assertEqual(approve.install_jobs("2026-12-01T14:01:23Z"), found)
        self.assertEqual(paths, ["/repos/c4pp4/g-unity7/actions/workflows/install.yml/runs"
                                 "?created=%3E%3D2026-12-01&per_page=100&page=1",
                                 "/repos/c4pp4/g-unity7/actions/runs/1/jobs?filter=all&per_page=100",
                                 "/repos/c4pp4/g-unity7/actions/runs/2/jobs?filter=all&per_page=100"])

    def test_rows_subtract_the_install_jobs(self):
        versions = [
            {"version": "1+gu7.35~26.10", "published": "2026-12-10T12:00:00Z", "daily": {}},
            {"version": "1+gu7.34~26.10", "published": "2026-12-05T12:00:00Z",
             "daily": {"2026-12-05": 3, "2026-12-06": 2, "2026-12-08": 1}},
            {"version": "1+gu7.33~26.10", "published": "2026-12-01T14:01:23Z",
             "daily": {"2026-12-01": 2, "2026-12-02": 2, "2026-12-06": 1}},
        ]
        ## Two jobs downloaded 1+gu7.33 and one 1+gu7.34. Launchpad has not
        ##  counted the downloads of 2026-12-09 yet, so the last job counts
        ##  for none.
        installs = ["2026-12-01T15:16:08Z", "2026-12-02T01:19:31Z", "2026-12-06T04:30:00Z",
                    "2026-12-09T04:30:00Z"]
        rows, last_day = approve.download_rows(versions, installs, "2026-12-10")
        self.assertEqual(last_day, "2026-12-08")
        self.assertEqual(rows, [
            {"version": "1+gu7.35~26.10", "published": "2026-12-10", "downloads": 0, "install": 0,
             "others": 0, "recent": 0},
            {"version": "1+gu7.34~26.10", "published": "2026-12-05", "downloads": 6, "install": 1,
             "others": 5, "recent": 5},
            {"version": "1+gu7.33~26.10", "published": "2026-12-01", "downloads": 5, "install": 2,
             "others": 3, "recent": 1}])
        ## Never below zero
        rows, _ = approve.download_rows(
            [{"version": "1+gu7.33~26.10", "published": "2026-12-01T14:01:23Z", "daily": {"2026-12-01": 1}}],
            installs[:1] * 2, "2026-12-03")
        self.assertEqual((rows[0]["install"], rows[0]["others"], rows[0]["recent"]), (2, 0, 0))

    def test_check_downloads(self):
        versions = [{"version": "1+gu7.33~26.10", "published": "2026-12-01T14:01:23Z",
                     "daily": {"2026-12-01": 2, "2026-12-02": 2}}]
        s = state()
        with mock.patch.object(lp, "download_counts", return_value=versions) as counts, \
                mock.patch.object(approve, "install_jobs",
                                  return_value=["2026-12-01T15:16:08Z", "2026-12-02T01:19:31Z"]) as jobs, \
                mock.patch.object(approve, "utc_now", return_value="2026-12-06T05:00:00Z"):
            approve.check_downloads(s)
        counts.assert_called_once_with(approve.CONFIG["main"], "g-unity7-desktop", approve.CONFIG["series"], 3)
        jobs.assert_called_once_with("2026-12-01T14:01:23Z")
        self.assertEqual(s["downloads"], {"rows": [{"version": "1+gu7.33~26.10", "published": "2026-12-01",
                                                    "downloads": 4, "install": 2, "others": 2, "recent": 2}],
                                          "last_day": "2026-12-02", "checked": "2026-12-06T05:00:00Z"})
        ## No version in the main PPA yet
        with mock.patch.object(lp, "download_counts", return_value=[]), \
                mock.patch.object(approve, "install_jobs") as jobs:
            approve.check_downloads(s)
        jobs.assert_not_called()
        self.assertEqual(s["downloads"]["rows"], [])

    def test_only_the_scheduled_update_checks_them_once_a_day(self):
        """cmd_refresh passes downloads, the commands do not: their jobs may
        not read the runs of install.yml. The check runs once a day, or at once
        with check."""
        old, now = "2026-12-01T00:00:00Z", approve.utc_now()
        for downloads, checked, check, calls in ((False, old, False, 0), (True, now, False, 0),
                                                 (True, old, False, 1), (True, now, True, 1)):
            s = state(drift_checked=now, downloads={"rows": [], "last_day": "", "checked": checked})
            with mock.patch.object(approve, "check_downloads") as check_downloads:
                self.refresh(s, check=check, downloads=downloads)
            self.assertEqual(check_downloads.call_count, calls, (downloads, checked, check))
        with mock.patch.object(approve, "find_issue", return_value=None), \
                mock.patch.object(approve, "refresh") as refresh:
            approve.cmd_refresh(argparse.Namespace(check=False))
        self.assertIs(refresh.call_args.kwargs["downloads"], True)

    def test_a_failed_check_keeps_the_last_counts(self):
        last = {"rows": [], "last_day": "2026-12-03", "checked": "2026-12-04T05:00:00Z"}
        s = state(drift_checked=approve.utc_now(), downloads=dict(last))
        versions = [{"version": "1+gu7.33~26.10", "published": "2026-12-01T14:01:23Z", "daily": {}}]
        forbidden = urllib.error.HTTPError("https://api.github.com", 403, "Forbidden", {}, None)
        with mock.patch.object(lp, "download_counts", return_value=versions), \
                mock.patch.object(approve, "github", side_effect=forbidden), \
                mock.patch("sys.stdout", new_callable=io.StringIO) as out, \
                mock.patch("sys.stderr", new_callable=io.StringIO):
            self.refresh(s, downloads=True)
        self.assertEqual(s["downloads"], last)
        self.assertIn("::warning::The check of the downloads from the main PPA failed.", out.getvalue())

    def test_render(self):
        rows = [{"version": "1+gu7.33~26.10", "published": "2026-12-01", "downloads": 4, "install": 2,
                 "others": 2, "recent": 2}]
        body = approve.render(state(downloads={"rows": rows, "last_day": "2026-12-03",
                                               "checked": "2026-12-06T05:00:00Z"}))
        ## The last section
        self.assertTrue(body.split("\n## ")[-1].startswith("Downloads from the main PPA\n"))
        self.assertIn("| `g-unity7-desktop` | In the main PPA since | Downloads | `install.yml` | Others | "
                      "Others, last 7 days |", body)
        self.assertIn("| `1+gu7.33~26.10` | 2026-12-01 | 4 | 2 | 2 | 2 |", body)
        self.assertIn("Launchpad counts the downloads by day: the last counted one is from 2026-12-03, "
                      "checked 2026-12-06.", body)
        body = approve.render(state(downloads={"rows": [], "last_day": "", "checked": "2026-12-06T05:00:00Z"}))
        self.assertIn("The main PPA has no `g-unity7-desktop` for this series yet.", body)
        ## Not checked yet
        self.assertNotIn("Downloads from the main PPA", approve.render(state()))


class MainWatch(unittest.TestCase):
    STAGING = "https://api.launchpad.net/devel/~c4pp4/+archive/ubuntu/g-unity7-staging"
    FOUND = [{"source": "hud", "version": "2+gu7.1~26.10", "series": "stonking", "status": "Pending",
              "created": "2026-11-25T12:00:00.000000+00:00", "copied_from": ""}]

    @staticmethod
    def entry(name, copied, status="Published"):
        return {"source_package_name": name, "source_package_version": "1+gu7.1~26.10",
                "distro_series_link": "https://api.launchpad.net/devel/ubuntu/stonking", "status": status,
                "date_created": "2026-11-25T12:00:00.000000+00:00", "copied_from_archive_link": copied}

    def test_only_copies_from_staging_belong_there(self):
        """/promote copies from staging; an upload has no copied_from_archive_link."""
        listings = {"Pending": [self.entry("hud", None, "Pending")],
                    "Published": [self.entry("unity", self.STAGING),
                                  self.entry("nemo", "https://api.launchpad.net/devel/~x/+archive/ubuntu/ppa"),
                                  self.entry("zim", "https://api.launchpad.net/devel/ubuntu/+archive/primary")]}
        with mock.patch.object(lp, "collection", side_effect=lambda url, params: listings[params["status"]]):
            found = lp.foreign_sources("c4pp4/g-unity7", "c4pp4/g-unity7-staging")
        self.assertEqual(sorted((s["source"], s["copied_from"], s["series"]) for s in found),
                         [("hud", "", "stonking"), ("nemo", "~x/+archive/ubuntu/ppa", "stonking"),
                          ("zim", "ubuntu/+archive/primary", "stonking")])

    def test_the_issue_warns_once_and_the_scheduled_run_fails(self):
        s = state()
        with mock.patch.object(lp, "foreign_sources", return_value=self.FOUND), \
                mock.patch("sys.stdout", new=io.StringIO()) as out:
            approve.check_main(s)
        self.assertIn("::error::hud 2+gu7.1~26.10 (stonking)", out.getvalue())
        body = approve.render(s)
        self.assertIn("## ⚠️ Not copied from staging", body)
        self.assertIn("| `hud` | `2+gu7.1~26.10` | stonking | Pending | 2026-11-25 12:00 | upload |", body)
        self.assertEqual(approve.load_state({"number": 1, "body": body}), s)
        with mock.patch.object(approve, "comment") as comment:
            approve.notify_new({"number": 1}, s)
            approve.notify_new({"number": 1}, s)
        comment.assert_called_once()
        self.assertIn("- `hud` `2+gu7.1~26.10` (stonking)", comment.call_args[0][1])
        with mock.patch.object(approve, "find_issue", return_value=None), \
                mock.patch.object(approve, "load_state", return_value=s), \
                mock.patch.object(approve, "refresh"), \
                self.assertRaises(SystemExit) as raised:
            approve.cmd_refresh(argparse.Namespace(check=False))
        self.assertIn("did not copy", str(raised.exception.code))

    def test_a_launchpad_error_keeps_the_last_check(self):
        s = state(foreign={"hud 2+gu7.1~26.10 stonking": self.FOUND[0]})
        with mock.patch.object(lp, "foreign_sources", side_effect=urllib.error.URLError("timed out")), \
                mock.patch("sys.stdout", new=io.StringIO()), \
                mock.patch("sys.stderr", new=io.StringIO()):
            approve.check_main(s)
        self.assertEqual(list(s["foreign"]), ["hud 2+gu7.1~26.10 stonking"])


class Series(unittest.TestCase):
    """Each series has its own approval issue, with the labels approve and
    series:<series>. The issue from the time with one series, without a series
    label, belongs to the first series."""
    ALL = {"all_series": ["stonking", "tenacious"]}

    @staticmethod
    def issue(number, *labels):
        return {"number": number, "labels": [{"name": n} for n in ("approve", *labels)]}

    def find(self, series, issues):
        with mock.patch.dict(approve.CONFIG, dict(self.ALL, series=series)), \
                mock.patch.object(approve, "github", return_value=issues):
            found = approve.find_issue()
        return found and found["number"]

    def test_find_issue(self):
        legacy, tenacious = self.issue(1), self.issue(5, "series:tenacious")
        self.assertEqual(self.find("stonking", [legacy, tenacious]), 1)
        self.assertEqual(self.find("tenacious", [legacy, tenacious]), 5)
        self.assertIsNone(self.find("tenacious", [legacy]))
        self.assertEqual(self.find("stonking", [legacy, self.issue(7, "series:stonking")]), 7)

    def test_save_adds_the_series_label_and_the_version(self):
        calls = []

        def github(method, path, data=None, raw=False):
            calls.append((method, path, data))
            if method == "GET":
                raise urllib.error.HTTPError(path, 404, "Not Found", {}, io.BytesIO())
            return {"number": 1}
        with mock.patch.dict(approve.CONFIG, dict(self.ALL, series="stonking", version="26.10")), \
                mock.patch.object(approve, "github", side_effect=github), \
                mock.patch.object(approve, "repo", return_value="c4pp4/g-unity7"):
            approve.save(self.issue(1), state())
            self.assertEqual(calls[0][:2], ("GET", "/repos/c4pp4/g-unity7/labels/series%3Astonking"))
            self.assertEqual(calls[1][0], "POST")
            self.assertEqual(calls[1][2]["name"], "series:stonking")
            self.assertEqual(calls[2][0], "PATCH")
            self.assertEqual(calls[2][2]["title"], "G Unity⁷ approvals: Ubuntu 26.10")
            self.assertEqual(calls[2][2]["labels"], ["approve", "series:stonking"])
            ## With the label, only the issue is updated
            calls.clear()
            approve.save(self.issue(1, "series:stonking"), state())
            self.assertEqual([c[0] for c in calls], ["PATCH"])
            self.assertNotIn("labels", calls[0][2])

    def save_new(self, lock=None, pin=None):
        """Save the state of a series without an issue, with a fake GitHub that
        has the series label and answers the lock with lock and the pin with
        pin (an exception is raised). Return the issue, the requests and the
        output."""
        calls = []

        def github(method, path, data=None, raw=False):
            calls.append((method, path, data))
            answer = {"/series%3Atenacious": {"name": "series:tenacious"},
                      "/issues": {"number": 2, "node_id": "I_2"}, "/lock": lock,
                      "/graphql": pin or {"data": {"pinIssue": {"issue": {"number": 2}}}}}
            result = next((v for k, v in answer.items() if path.endswith(k)), None)
            if isinstance(result, Exception):
                raise result
            return result
        with mock.patch.dict(approve.CONFIG, dict(self.ALL, series="tenacious", version="27.04")), \
                mock.patch.object(approve, "github", side_effect=github), \
                mock.patch.object(approve, "repo", return_value="c4pp4/g-unity7"), \
                mock.patch("sys.stdout", new=io.StringIO()) as out:
            issue = approve.save(None, state(inactive_days=approve.INACTIVE_DAYS))
        return issue, calls, out.getvalue()

    def test_a_new_issue_is_locked_and_pinned(self):
        issue, calls, out = self.save_new()
        self.assertEqual(issue["number"], 2)
        self.assertEqual([c[:2] for c in calls], [("GET", "/repos/c4pp4/g-unity7/labels/series%3Atenacious"),
                                                  ("POST", "/repos/c4pp4/g-unity7/issues"),
                                                  ("PUT", "/repos/c4pp4/g-unity7/issues/2/lock"),
                                                  ("POST", "https://api.github.com/graphql")])
        self.assertIn("pinIssue", calls[3][2]["query"])
        self.assertEqual(calls[3][2]["variables"], {"id": "I_2"})
        self.assertNotIn("::warning::", out)

    def test_a_failed_lock_or_pin_only_warns(self):
        forbidden = urllib.error.HTTPError("lock", 403, "Forbidden", {}, io.BytesIO())
        self.addCleanup(forbidden.close)
        for pin, reason in (({"errors": [{"message": "Pinning failed"}]}, "Pinning failed"),
                            (urllib.error.URLError("down"), "<urlopen error down>")):
            issue, calls, out = self.save_new(lock=forbidden, pin=pin)
            self.assertEqual(issue["number"], 2)
            self.assertEqual(calls[-1][1], "https://api.github.com/graphql")
            self.assertIn("::warning::Locking issue #2 failed (HTTP Error 403: Forbidden). "
                          "Lock it by hand: gh issue lock 2", out)
            self.assertIn(f"::warning::Pinning issue #2 failed ({reason}).", out)
            self.assertIn("gh issue pin 2", out)

    def test_the_issues_of_dropped_series_are_closed_and_unpinned(self):
        """Only an approval issue whose series is no longer uploaded is closed
        and unpinned, not that of an uploaded series, the issue without a
        series label, a pull request or another issue."""
        def listed(number, *labels):
            return {"number": number, "labels": [{"name": n} for n in labels]}

        def pinned(number, *labels):
            return {"issue": {"id": f"I_{number}", "number": number,
                              "labels": {"nodes": [{"name": n} for n in labels]}}}
        open_issues = [listed(1, "approve", "series:stonking"), listed(2, "approve", "series:tenacious"),
                       listed(3, "approve"), listed(4, "series:stonking"),
                       dict(listed(5, "approve", "series:stonking"), pull_request={})]
        answer = {"data": {"repository": {"pinnedIssues": {"nodes": [
            pinned(1, "approve", "series:stonking"), pinned(2, "approve", "series:tenacious"),
            pinned(4, "series:stonking"), pinned(6)]}}}}
        calls = []

        def github(method, path, data=None, raw=False):
            calls.append((method, path, data))
            if method != "POST":
                return open_issues if method == "GET" else {}
            return answer if "pinnedIssues" in data["query"] else {"data": {"unpinIssue": {}}}
        with mock.patch.dict(approve.CONFIG, all_series=["tenacious"]), \
                mock.patch.object(approve, "github", side_effect=github), \
                mock.patch.object(approve, "repo", return_value="c4pp4/g-unity7"), \
                mock.patch("sys.stdout", new=io.StringIO()) as out:
            approve.retire_dropped()
        self.assertEqual(calls[0][:2], ("GET", "/repos/c4pp4/g-unity7/issues?labels=approve&state=open&per_page=100"))
        self.assertEqual(calls[1], ("PATCH", "/repos/c4pp4/g-unity7/issues/1", {"state": "closed"}))
        self.assertEqual(calls[2][2]["variables"], {"owner": "c4pp4", "name": "g-unity7"})
        self.assertEqual([c[2]["variables"] for c in calls[3:]], [{"id": "I_1"}])
        self.assertIn("unpinIssue", calls[3][2]["query"])
        self.assertEqual(out.getvalue(), "Closed issue #1 of stonking, which config.sh no longer uploads.\n"
                                         "Unpinned issue #1 of stonking, which config.sh no longer uploads.\n")

    def test_a_failed_close_or_unpin_only_warns(self):
        """A failed close does not stop the unpin, and neither raises."""
        with mock.patch.object(approve, "github", side_effect=[urllib.error.URLError("down"),
                                                               {"errors": [{"message": "Bad credentials"}]}]), \
                mock.patch.object(approve, "repo", return_value="c4pp4/g-unity7"), \
                mock.patch("sys.stdout", new=io.StringIO()) as out:
            approve.retire_dropped()
        self.assertEqual(out.getvalue(),
                         "::warning::Closing the issues of the dropped series failed (<urlopen error down>).\n"
                         "::warning::Unpinning the issues of the dropped series failed (Bad credentials).\n")

    def test_unknown_series(self):
        with self.assertRaises(SystemExit):
            approve.config("nosuchseries")
        self.assertEqual(approve.config()["series"], approve.CONFIG["all_series"][0])

    def test_the_main_ppa_check_shows_the_versions_of_the_series(self):
        found = [dict(MainWatch.FOUND[0], series=series) for series in ("stonking", "tenacious", "resolute")]
        for series, expected in (("stonking", ["hud 2+gu7.1~26.10 resolute", "hud 2+gu7.1~26.10 stonking"]),
                                 ("tenacious", ["hud 2+gu7.1~26.10 tenacious"])):
            s = state()
            with mock.patch.dict(approve.CONFIG, dict(self.ALL, series=series)), \
                    mock.patch.object(lp, "foreign_sources", return_value=found), \
                    mock.patch("sys.stdout", new=io.StringIO()):
                approve.check_main(s)
            self.assertEqual(sorted(s["foreign"]), expected)


class ChangedLines(unittest.TestCase):
    def test_file_headers_and_lines_that_look_like_them(self):
        diff = ("--- a/f\n+++ b/f\n@@ -1,3 +1,3 @@\n ctx\n--- removed comment\n-old\n+new\n"
                "+++ added line\n-- \n2.56.1\n")
        out = subprocess.run(["bash", "-c", "source scripts/lib.sh; changed_lines"], cwd=ROOT, input=diff,
                             capture_output=True, text=True, check=True).stdout
        self.assertEqual(out.splitlines(), ["--- removed comment", "-old", "+new", "+++ added line", "-- "])


class DebianReview(unittest.TestCase):
    """The debian/ changes in the review: against Ubuntu, with a binary file as
    one line, and since the version in staging."""

    @staticmethod
    def write(path, data):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(data)

    def bash(self, script, *args, stdin=""):
        return subprocess.run(["bash", "-c", f'source "$1"/scripts/lib.sh; shift; {script}', "-", ROOT, *args],
                              input=stdin, capture_output=True, text=True, errors="replace", check=True).stdout

    def test_changes_against_ubuntu(self):
        """The overlay patches in debian/patches/g-unity7/ and their series lines
        are left out, a binary file is one line with its size, and -Nura for the
        hash shows it as text."""
        with tempfile.TemporaryDirectory() as work:
            self.write(f"{work}/debian.orig/patches/series", b"ubuntu.patch\n")
            self.write(f"{work}/debian.orig/g-unity7/old.png", b"\x89PNG\x00old")
            self.write(f"{work}/tree/debian/patches/series", b"ubuntu.patch\ng-unity7/x.patch\n")
            self.write(f"{work}/tree/debian/patches/g-unity7/x.patch", b"--- a\n+++ b\n")
            self.write(f"{work}/tree/debian/g-unity7/old.png", b"\x89PNG\x00newer")
            self.write(f"{work}/tree/debian/g-unity7/new.png", b"\x89PNG\x00")
            review = self.bash('debian_changes "$1" -Nur | debian_binary_lines "$1"', work)
            self.assertIn("Binary file debian/g-unity7/new.png: added, 5 bytes\n", review)
            self.assertIn("Binary file debian/g-unity7/old.png: 8 → 10 bytes\n", review)
            self.assertNotIn("x.patch", review)
            hashed = self.bash('debian_changes "$1" -Nura', work)
            self.assertNotIn("Binary", hashed)
            self.assertRegex(hashed, r"\n\+.PNG")
            self.assertNotIn("x.patch", hashed)

    def test_since_staging(self):
        """Added, changed and removed files, with the target of a symlink and
        the size of a binary file; the changelog and unchanged files are left
        out."""
        with tempfile.TemporaryDirectory() as tmp:
            old, new = f"{tmp}/old", f"{tmp}/new"
            for name, data in (("control", b"a\n"), ("rules", b"x\n"), ("old.txt", b"gone\n"),
                               ("changelog", b"v1\n"), ("icon.png", b"\x89PNG\x00")):
                self.write(f"{old}/{name}", data)
            for name, data in (("control", b"a\n"), ("rules", b"y\n"), ("changelog", b"v2\n"),
                               ("g-unity7/icons/x.svg", b"<svg/>\n"), ("icon.png", b"\x89PNG\x00\x01\x02")):
                self.write(f"{new}/{name}", data)
            os.symlink("rules", f"{old}/link")
            os.symlink("control", f"{new}/link")
            self.assertEqual(self.bash('debian_since "$1" "$2"', old, new).splitlines(), [
                "- added: `debian/g-unity7/icons/x.svg`",
                "- changed: `debian/icon.png` (binary, 5 → 7 bytes)",
                "- changed: `debian/link` (symlink to `control`)",
                "- removed: `debian/old.txt`",
                "- changed: `debian/rules`"])


class RulesAddTarget(unittest.TestCase):
    """rules_add_target in lib.sh appends a target to debian/rules, but not one
    that debian/rules has already, whose recipe make would replace."""

    def add(self, tmp, *args):
        return subprocess.run(["bash", "-c", 'source "$1"/scripts/lib.sh; shift; rules_add_target "$@"', "-",
                               ROOT, *args], cwd=tmp, capture_output=True, text=True)

    def test_add_and_refuse(self):
        rules_text = "%:\n\tdh $@\n\noverride_dh_auto_install:\n\tdh_auto_install\n"
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, "debian"))
            rules = os.path.join(tmp, "debian", "rules")
            with open(rules, "w") as f:
                f.write(rules_text)
            self.assertNotEqual(self.add(tmp, "override_dh_auto_install", "true").returncode, 0)
            with open(rules) as f:
                self.assertEqual(f.read(), rules_text)
            self.assertEqual(self.add(tmp, "--comment", "G Unity⁷: why", "execute_after_dh_install",
                                      "install a \\", "\tb").returncode, 0)
            with open(rules) as f:
                self.assertEqual(f.read(), rules_text + "\n# G Unity⁷: why\nexecute_after_dh_install:\n"
                                 "\tinstall a \\\n\t\tb\n")


class VersionMark(unittest.TestCase):
    """The mark between the base and +gu7 (version_mark in lib.sh): the version
    built on an Ubuntu update of the base is higher than the one built on the
    base, which is higher than the base and lower than the update."""
    MARKS = {"6.6.4-1": "a", "0.9.35+20.04.20191129-4": "a", "49.4": "a", "7.7.1-0ubuntu3": "",
             "1.5.34-1ubuntu3.1": "", "1.2build1": "", "26.10.2ubuntu": "0"}
    UPDATES = [("6.6.4-1", "6.6.4-1ubuntu0.1"), ("6.6.4-1", "6.6.4-1build1"), ("6.6.4-1", "6.6.4-1.1"),
               ("6.6.4-1", "6.6.4-2"), ("49.4", "49.4build1"), ("49.4", "49.4.1"),
               ("7.7.1-0ubuntu3", "7.7.1-0ubuntu3.1"), ("7.7.1-0ubuntu3", "7.7.1-0ubuntu4"),
               ("1.5.34-1ubuntu3.1", "1.5.34-1ubuntu3.2"), ("1.2build1", "1.2build2"),
               ("26.10.2ubuntu", "26.10.2ubuntu0.1"), ("26.10.2ubuntu", "26.10.2ubuntu1")]

    @staticmethod
    def mark(base):
        return subprocess.run(["bash", "-c", 'source scripts/lib.sh; version_mark "$1"', "-", base], cwd=ROOT,
                              capture_output=True, text=True, check=True).stdout.strip()

    def test_marks(self):
        for base, mark in self.MARKS.items():
            self.assertEqual(self.mark(base), mark, base)

    def test_versions_of_updates_are_higher(self):
        for base, update in self.UPDATES:
            old = f"{base}{self.mark(base)}+gu7.7~26.10"
            new = f"{update}{self.mark(update)}+gu7.1~26.10"
            self.assertGreater(lp.version_cmp(new, old), 0, (new, old))
            self.assertGreater(lp.version_cmp(old, base), 0, (old, base))
            self.assertLess(lp.version_cmp(old, update), 0, (old, update))

    def test_base_with_its_mark_is_the_same_version(self):
        """dpkg sorts a base that ends with a letter and the base with the mark 0
        the same; the check for packages behind must not see a newer version."""
        self.assertEqual(lp.version_cmp("26.10.2ubuntu", "26.10.2ubuntu0"), 0)
        self.assertEqual(lp.version_cmp("26.10.2ubuntu0", "26.10.2ubuntu"), 0)
        self.assertEqual(lp.version_cmp("1.0", "1.0"), 0)
        self.assertEqual(lp.version_cmp("1.0", "1.0.1"), -1)
        self.assertEqual(lp.version_cmp("1.0.1", "1.0"), 1)


if __name__ == "__main__":
    unittest.main()
