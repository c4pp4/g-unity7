#!/usr/bin/python3 -I
"""Manage the G Unity⁷ approval issue of a series: versions waiting for review
before the upload to the staging PPA, versions waiting for promotion to the
main PPA, builds that are behind Ubuntu and Debian, overlay and archive changes
for the ports, the downloads of g-unity7-desktop from the main PPA, and the
commands given in its comments. Each series in
config.sh has its own issue, with the labels approve and series:<series>. A new
issue is locked, so that only the collaborators and the bot can comment on it,
and pinned above the issue list. The daily check closes and unpins the issue of
a series that config.sh no longer uploads.

Commands (in comments by the repository owner):
  /upload [<package>[=<version>]...]
                           upload the reviewed source packages to staging
  /reject <package>...     drop versions waiting for review
  /promote [<package>...] [--force] [--dry-run]
                           copy built versions from staging to the main PPA
  /retry <source> <version>
                           retry the failed builds of a version in staging
  /ported <name>...        record that the ports (or other items) of the
                           section with overlay changes were checked

Environment: GITHUB_TOKEN, GITHUB_REPOSITORY, OVERLAY_DIR (a checkout with the
history since the overlay commits in the state), LP_CREDENTIALS_FILE (for
/promote and /retry), and the GPG variables of upload.sh (for /upload).
"""

import argparse
import base64
import datetime
import gzip
import hashlib
import http.client
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
import zipfile
import zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lp  # noqa: E402

SCRIPTS = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(SCRIPTS)
## The approval issues have the label LABEL. The issue of a series also has
##  the label SERIES_LABEL, and its title ends with the Ubuntu version.
LABEL = "approve"
SERIES_LABEL = "series:{}"
TITLE = "G Unity⁷ approvals"
## The state in the issue body. An edit in the browser makes the line ends \r\n.
STATE_RE = re.compile(r"<!-- g-unity7-state\r?\n(.*?)\r?\n-->", re.S)
## The format of the state in the issue body: 2 is JSON compressed with gzip, in
##  base64 lines. load_state() also reads 1, plain JSON.
STATE_VERSION = 2
## GitHub refuses an issue body of more than 65536 characters. save() shortens
##  a body longer than BODY_MAX, which leaves a margin: first the texts of the
##  Reason and Changes columns to SHORT_TEXT characters, then it leaves out the
##  last lines.
BODY_MAX = 60000
SHORT_TEXT = 80
## The name of a build job in a ppa.yml run: the job ppa of ppa.yml runs
##  ppa-series.yml for each series, whose job build runs for each package.
##  tests/scripts checks it against the workflows.
BUILD_JOB = r"ppa \({series}\) / build \({package}\)"
## Pause between uploads (seconds).
UPLOAD_PAUSE = 60
## upload.sh tries dput four times with pauses. One try takes up to 10 min, plus
##  1 s per MB for the orig tarballs of Firefox and Thunderbird.
UPLOAD_TIMEOUT = 3 * 60 * 60
## GitHub stops a job after 6 hours. No upload starts after this many seconds
##  of an /upload command, so that the last one can finish, Launchpad can list
##  it (STAGING_WAIT) and the issue is saved.
UPLOAD_BUDGET = 6 * 60 * 60 - UPLOAD_TIMEOUT - 30 * 60
## Launchpad lists an uploaded version in the PPA only after it has processed
##  the upload, seconds or minutes later (from 4 to 92 s on 2026-12-03). The
##  issue is updated after the uploads when staging lists the new versions, so
##  that the table of promotion shows them: checked every STAGING_POLL seconds,
##  for at most STAGING_WAIT seconds.
STAGING_POLL = 15
STAGING_WAIT = 5 * 60
## Launchpad counts as down after this many packages in a row without a state.
##  The remaining packages also keep their rows from the last update.
LP_FAILURES_MAX = 3
LP_ERRORS = (urllib.error.URLError, http.client.HTTPException, TimeoutError, ConnectionError,
             ValueError)
## GitHub sometimes answers 5xx or times out, so a request is tried again after
##  these pauses (in seconds). A 4xx error is final. A POST, which could add a
##  second comment, is tried again only after a 502, 503 or 504.
GITHUB_PAUSES = (10, 30, 60)
## The errors of a GitHub request after its last try, and of a GraphQL answer
##  with errors (see graphql)
GITHUB_ERRORS = (urllib.error.URLError, http.client.HTTPException, TimeoutError, ConnectionError,
                 ValueError)
STATE_ICONS = {"ok": "✅", "building": "⏳", "failed": "❌", "missing": "❔"}
## The groups in the order of /promote. GROUP_NEEDS names the packages that the
##  members of a group need: Firefox and Thunderbird need g-unity7-apt-pin of
##  the desktop group and the patched GTK of their own group, which is copied
##  first.
GROUP_ORDER = ("desktop", "mozilla", "")
GROUP_NEEDS = {"mozilla": ("g-unity7-apt-pin", "gtk+3.0")}
## The ports that are built from Debian's Firefox and Thunderbird ESR: the issue
##  shows a Mozilla release that Debian has not packaged after MOZILLA_GRACE.
##  Debian skips some releases (Thunderbird 153.1.1 and 153.3.1).
MOZILLA_PRODUCTS = {"firefox": "LATEST_FIREFOX_VERSION", "thunderbird": "THUNDERBIRD_ESR"}
MOZILLA_URL = "https://product-details.mozilla.org/1.0/{}_versions.json"
MOZILLA_GRACE = 3 * 24 * 60 * 60
## Copied last in its group: the metapackage depends on the other members
META = "g-unity7-meta"
## The ports were compared with the ebuilds and ehooks of the overlay on
##  2026-11-16 and follow its changes up to this commit. A port that has no
##  commit of its own in the state was checked against this one.
PORTED_BASE = "611f038323f8eb05c252c29105b88106815e7946"
OVERLAY_REPO = "c4pp4/gentoo-unity7"
## g-unity7-desktop was compared with the seeds (desktop, desktop-recommends)
##  of this version of ubuntu-unity-meta. The issue of a new series starts
##  from it, so that it shows a newer version; /ported records the next
##  comparison in the issue.
SEEDS_CHECKED = "0.30"
## Seconds between two checks for changes of the overlay and the archive, and
##  how long a package is behind Ubuntu or Debian before the issue shows it
DRIFT_INTERVAL = 24 * 60 * 60
## The scheduled update shows the downloads of DOWNLOADS_PACKAGE from the main
##  PPA, checked once a day (DRIFT_INTERVAL): of its last DOWNLOADS_VERSIONS
##  versions, in all and in the last DOWNLOADS_DAYS days. Every system
##  downloads each version of the metapackage once.
DOWNLOADS_PACKAGE = "g-unity7-desktop"
DOWNLOADS_VERSIONS = 3
DOWNLOADS_DAYS = 7
## The jobs of install.yml that install from the main PPA, one for each series
##  (see WorkflowContract). Its runs before 2026-12-02 had one series and the
##  job "install (main)".
INSTALL_WORKFLOW = "install.yml"
INSTALL_JOB_RE = re.compile(r"install \((?:(?P<series>[^,()]+), )?main\)")
## GitHub disables the scheduled workflows of a public repository after 60
##  days without activity. The issue warns this many days after the last
##  commit.
INACTIVE_DAYS = 45


def config(series=""):
    """Return the variables of config.sh for a series, by default the first one
    of SERIES: the series and its Ubuntu version, all series, the PPAs, the
    version tag and the series whose issue reports the overlay changes."""
    out = subprocess.run(
        ["bash", "-c", f'source "{REPO_ROOT}/config.sh"; series=${{1:-${{SERIES[0]}}}}; '
         'echo "$series"; echo "${SERIES_VERSION[$series]:-}"; echo "${SERIES[*]}"; '
         'echo "${SERIES_CHECK_ONLY[*]}"; echo "${PPA_STAGING}"; echo "${PPA_MAIN}"; echo "${VERSION_TAG}"; '
         'for s in "${SERIES[@]}"; do [[ -n ${OVERLAY_REF[$s]:-} ]] || printf "%s " "$s"; done; echo',
         "config", series],
        check=True, capture_output=True, text=True).stdout.split("\n")
    if not out[1]:
        sys.exit(f"approve.py: unknown series {out[0]}, see config.sh")
    ## The series with an approval issue: SERIES without SERIES_CHECK_ONLY
    uploaded = [s for s in out[2].split() if s not in out[3].split()]
    ## The overlay changes go to one issue: that of the first of them that is
    ##  built from the overlay's master (OVERLAY_REF empty)
    overlay_series = next((s for s in uploaded if s in out[7].split()), None)
    return {"series": out[0], "version": out[1], "all_series": uploaded, "staging": out[4],
            "main": out[5], "tag": out[6], "overlay_series": overlay_series}


CONFIG = config()


## GitHub API.

def github(method, path, data=None, raw=False):
    url = path if path.startswith("https://") else f"https://api.github.com{path}"
    for pause in (*GITHUB_PAUSES, None):
        request = urllib.request.Request(url, method=method,
                                         data=json.dumps(data).encode() if data is not None else None)
        request.add_unredirected_header("Authorization", f"Bearer {os.environ['GITHUB_TOKEN']}")
        request.add_header("Accept", "application/vnd.github+json")
        request.add_header("X-GitHub-Api-Version", "2022-11-28")
        try:
            with urllib.request.urlopen(request, timeout=120) as response:
                body = response.read()
            break
        except urllib.error.HTTPError as error:
            if error.code < 500 or pause is None or (method == "POST" and error.code not in (502, 503, 504)):
                raise
            reason = f"HTTP {error.code}"
        except (urllib.error.URLError, http.client.HTTPException, TimeoutError, ConnectionError) as error:
            if pause is None or method == "POST":
                raise
            reason = f"{type(error).__name__}: {error}"
        print(f"approve.py: {method} {url}: {reason}, trying again in {pause} s", file=sys.stderr)
        time.sleep(pause)
    if raw:
        return body
    return json.loads(body) if body else None


def repo():
    return os.environ["GITHUB_REPOSITORY"]


def label_names(issue):
    return {label["name"] for label in issue.get("labels", [])}


def find_issue(series=None):
    """The approval issue of the series (by default CONFIG["series"]) is the
    oldest issue with the label and the label of the series. For the first
    series of SERIES, it is also the oldest issue with the label and no series
    label, from the time with one series; save() adds the series label to it.
    The workflows take the series of a command from the label of its issue."""
    series = series or CONFIG["series"]
    issues = [i for i in github("GET", f"/repos/{repo()}/issues?labels={LABEL}&state=all&per_page=100")
              if "pull_request" not in i]
    label = SERIES_LABEL.format(series)
    found = [i for i in issues if label in label_names(i)]
    if not found and series == CONFIG["all_series"][0]:
        found = [i for i in issues if not any(n.startswith(SERIES_LABEL.format("")) for n in label_names(i))]
    return min(found, key=lambda i: i["number"]) if found else None


def ensure_label(name):
    """Create the label if the repository does not have it yet."""
    try:
        github("GET", f"/repos/{repo()}/labels/{urllib.parse.quote(name, safe='')}")
    except urllib.error.HTTPError as error:
        if error.code != 404:
            raise
        github("POST", f"/repos/{repo()}/labels",
               {"name": name, "color": "ededed", "description": "Approval issue of this Ubuntu series"})


def encode_state(state):
    """Return the state for the issue body: JSON compressed with gzip, in base64
    lines, which base64 -d | gunzip reads. It has a quarter to a half of the
    characters of the JSON, and a text with --> cannot end the HTML comment
    around it."""
    data = json.dumps(state, ensure_ascii=False, separators=(",", ":")).encode()
    return base64.encodebytes(gzip.compress(data, mtime=0)).decode().rstrip("\n")


def decode_state(text):
    """Return the state from the issue body: compressed (format 2) or plain JSON
    (format 1)."""
    if text.lstrip().startswith("{"):
        return json.loads(text)
    return json.loads(gzip.decompress(base64.b64decode(text)))


def load_state(issue):
    state = {}
    if issue and issue.get("body"):
        match = STATE_RE.search(issue["body"])
        if match:
            try:
                state = decode_state(match.group(1))
            except (ValueError, OSError, EOFError, zlib.error) as error:
                sys.exit(f"approve.py: the state in the body of issue #{issue['number']} cannot be read "
                         f"({error}); repair the body")
    if state.get("version", STATE_VERSION) > STATE_VERSION:
        sys.exit("approve.py: a newer approve.py wrote the state of the issue")
    state["version"] = STATE_VERSION
    for key in ("review", "rejected", "uptodate", "promote", "seen", "ported", "drift", "behind",
                "failed_builds", "plan_errors", "mozilla", "foreign", "downloads"):
        state.setdefault(key, {})
    state.setdefault("stale", [])
    state.setdefault("drift_checked", "")
    state.setdefault("inactive_days", 0)
    return state


def comment(issue, text):
    github("POST", f"/repos/{repo()}/issues/{issue['number']}/comments", {"body": text})


## Packages and Launchpad.

def packages():
    out = subprocess.run([f"{SCRIPTS}/packages.sh", "--series", CONFIG["series"], "--input", overlay_dir()],
                         check=True, capture_output=True, text=True).stdout
    return {p["name"]: p for p in json.loads(out)}


def newer(a, b):
    return not b or lp.version_cmp(a, b) > 0


def utc_now():
    """The time as GitHub writes it, which compares as text."""
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def seconds_since(text):
    """Return the seconds since a time written by utc_now."""
    then = time.mktime(time.strptime(text, "%Y-%m-%dT%H:%M:%SZ"))
    return time.mktime(time.gmtime()) - then


def base_of(version):
    return re.sub(rf"\+{re.escape(CONFIG['tag'])}\.\d+~[\d.]+$", "", version)


def describe_changes(new, old):
    """Describe the patch changes between new and old ({name: hash})."""
    if not old:
        return "new package"
    changes = []
    for verb, names in (("added", [n for n in new if n not in old]),
                        ("updated", [n for n in new if n in old and old[n] != new[n]]),
                        ("removed", [n for n in old if n not in new])):
        if names:
            changes.append(f"{verb}: {', '.join(names)}")
    return "; ".join(changes)


def waiting_groups(state, pkgs):
    """Return the members of each group that still wait for review. A group is
    not complete in staging until they are uploaded or rejected."""
    groups = {}
    for name in state["review"]:
        group = pkgs.get(name, {}).get("group")
        if group:
            groups.setdefault(group, []).append(name)
    return groups


def promote_rows(pkgs, old=None):
    """Return the rows of the packages whose staging version is newer than in
    the main PPA, and the names of the packages that Launchpad gave no state
    for. A row from the last update (old) with the same versions is kept
    without queries once its build is ✅, before that only its build state is
    queried. Without old, a Launchpad error is raised. With it, a package keeps
    its row. A kept row gets the group and source of package.sh, which may have
    changed."""
    series = CONFIG["series"]
    old_rows = old or {}
    rows, stale = {}, []
    try:
        staging_list = lp.ppa_sources(CONFIG["staging"], series)
        main_list = lp.ppa_sources(CONFIG["main"], series)
    except LP_ERRORS:
        if old is None:
            raise
        traceback.print_exc()
        return {name: kept(row, pkgs.get(name)) for name, row in old_rows.items()}, sorted(pkgs)
    failures = 0
    for name, pkg in pkgs.items():
        staging = staging_list.get(pkg["source"])
        main = main_list.get(pkg["source"], {})
        if not staging or (main and not newer(staging["version"], main["version"])):
            continue
        prev = old_rows.get(name)
        if not (prev and prev["staging"] == staging["version"]
                and prev["main"] == main.get("version", "")):
            prev = None
        if prev and prev["state"] == "ok":
            rows[name] = kept(prev, pkg)
            continue
        if old is not None and failures >= LP_FAILURES_MAX:
            if name in old_rows:
                rows[name] = kept(old_rows[name], pkg)
            stale.append(name)
            continue
        try:
            rows[name] = promote_row(pkg, staging, main, prev)
            ## When the table first showed this version: /promote refuses a row
            ##  that appeared after its command
            rows[name]["shown"] = prev.get("shown", "") if prev else utc_now()
            failures = 0
        except LP_ERRORS:
            if old is None:
                raise
            traceback.print_exc()
            failures += 1
            if name in old_rows:
                rows[name] = kept(old_rows[name], pkg)
            stale.append(name)
    return rows, stale


def kept(row, pkg):
    """Return a row from the last update with the group and source of the
    package now."""
    return dict(row, group=pkg["group"], source=pkg["source"]) if pkg else row


def check_main(state):
    """Record the versions in the main PPA that /promote did not copy from
    staging: an upload signed with the key of the launchpad environment, or a
    copy from another archive. The scripts never do either, and
    unattended-upgrades installs them on the users' systems. Each issue shows
    those of its series, the issue of the first series also those of a series
    that config.sh does not have. A Launchpad error keeps the items of the last
    check."""
    try:
        found = [s for s in lp.foreign_sources(CONFIG["main"], CONFIG["staging"])
                 if s["series"] == CONFIG["series"]
                 or (CONFIG["series"] == CONFIG["all_series"][0] and s["series"] not in CONFIG["all_series"])]
    except LP_ERRORS:
        traceback.print_exc()
        print("::warning::The check of the main PPA failed. Its section keeps the items of the last check.")
        return
    state["foreign"] = {f"{s['source']} {s['version']} {s['series']}": s for s in found}
    for s in found:
        print(f"::error::{s['source']} {s['version']} ({s['series']}) is in ppa:{CONFIG['main']}, "
              f"but /promote did not copy it from ppa:{CONFIG['staging']}")


def security_fix(upstream, since):
    """Return whether one of the Ubuntu or Debian changelog entries (upstream,
    newest first, from lp.parse_changelog) that are newer than version since
    names a CVE or a Mozilla security advisory."""
    for version, security in upstream:
        if version == since or lp.version_cmp(version, since) <= 0:
            return False
        if security:
            return True
    return False


def promote_row(pkg, staging, main, prev=None):
    """Return the row of a package whose staging version (a publication from
    lp.ppa_sources) is newer than in the main PPA (a publication, or {}). The
    changes of a row with the same versions from the last update (prev) are
    kept, and only the build state is queried."""
    state = lp.build_state_of(staging)
    if prev:
        changes, security = prev["changes"], prev["security"]
    else:
        data = lp.changelog_data(staging)
        main_data = lp.changelog_data(main) if main else {}
        changes = describe_changes(data.get("patches", {}), main_data.get("patches")) if main else "new package"
        if main and not changes:
            if base_of(staging["version"]) != base_of(main["version"]):
                changes = "rebased on " + (data.get("base") or base_of(staging["version"]))
            else:
                changes = "rebuild"
        security = bool(main) and security_fix(data.get("upstream", []), base_of(main["version"]))
    return {
        "source": pkg["source"],
        "group": pkg["group"],
        "staging": staging["version"],
        "main": main.get("version", ""),
        "state": state["state"],
        "builds": [b for b in state.get("builds", [])
                   if b["buildstate"] != "Successfully built"],
        "changes": changes,
        "security": security,
    }


## Overlay and archive changes that the ports may need (drift).

def overlay_dir():
    return os.environ.get("OVERLAY_DIR", os.path.join(REPO_ROOT, "..", "gentoo-unity7"))


def overlay_git(*args):
    return subprocess.run(["git", "-c", "safe.directory=*", "-C", overlay_dir(), *args],
                          check=True, capture_output=True, text=True).stdout


def overlay_head():
    """Return the commit of the overlay checkout."""
    return overlay_git("rev-parse", "HEAD").strip()


def port_pattern(overlay_pkg, variants=()):
    """Return the regular expression for the overlay files that a port follows
    by hand: those of its ebuild directory, or of its ehooks directory with the
    versioned ones (firefox-160:rapid for firefox:rapid), but not files/, which
    the input hash covers, Manifest and metadata.xml. The patches in files/
    that the port replaces with a variant of its own (variants) are followed
    too: a change of them changes the input hash, but the build with the
    variant finds the staging version up to date."""
    name, _, slot = overlay_pkg.partition(":")
    slot = f":{slot}" if slot else ""
    if name.startswith("ehooks/"):
        directory = rf"{re.escape(name)}(-[0-9][0-9.]*)?{re.escape(slot)}/"
        rest = r"(?!files/)"
    else:
        directory = rf"{re.escape(name)}/"
        rest = r"(?!files/|Manifest$|metadata\.xml$)"
    if variants:
        rest = rf"(?:{rest}|files/(?:{'|'.join(re.escape(v) for v in variants)})$)"
    return re.compile(directory + rest)


def follow_patterns(pkg):
    """Return the regular expressions of the overlay files that a package
    follows: those of its overlay package with the variants of its patches,
    and those of the overlay packages in OVERLAY_FOLLOW."""
    patterns = []
    if pkg.get("overlay_pkg"):
        patterns.append(port_pattern(pkg["overlay_pkg"], pkg.get("variants", ())))
    patterns += [port_pattern(name) for name in pkg.get("follow", ())]
    return patterns


def overlay_changes(base, head):
    """Return the files that the overlay changed from commit base to head, with
    both names of a renamed file; the renamed files that git finds, both names
    mapped to the pair (old name, new name); and the link to the comparison on
    GitHub, which finds the same renames. The overlay checkout needs the history
    since base. The compare API of GitHub would list at most 300 files."""
    out = overlay_git("diff", "--name-only", "--no-renames", "-z", base, head)
    files = [f for f in out.split("\0") if f]
    fields = overlay_git("diff", "--name-status", "--find-renames", "-z", base, head).split("\0")
    renames = {}
    i = 0
    while i < len(fields) and fields[i]:
        status = fields[i]
        names = fields[i + 1:i + (3 if status[0] in "RC" else 2)]
        i += 1 + len(names)
        if status[0] == "R":
            renames[names[0]] = renames[names[1]] = tuple(names)
    return files, renames, f"https://github.com/{OVERLAY_REPO}/compare/{base[:12]}...{head[:12]}"


def diff_link(label, url, path):
    """Return a link to the diff of a file in the comparison at url. GitHub
    marks the diff with the SHA-256 of the name that it shows, the new name of
    a renamed file, and scrolls to it once it is loaded."""
    return f"[{label}]({url}#diff-{hashlib.sha256(path.encode()).hexdigest()})"


def file_links(files, renames, url, limit=5):
    """Return the number of changed files in files, a renamed file once, and
    the links to the diffs of the first limit of them in the comparison at url:
    GitHub has no link to the diffs of some files only."""
    entries = list(dict.fromkeys(renames.get(f, (f, f)) for f in files))
    links = []
    for old, new in entries[:limit]:
        if old == new:
            label = f"`{new}`"
        else:
            shown = os.path.basename(new) if os.path.dirname(old) == os.path.dirname(new) else new
            label = f"`{old}` → `{shown}`"
        links.append(diff_link(label, url, new))
    return len(entries), ", ".join(links) + (", …" if len(entries) > limit else "")


def last_change(base, head, paths):
    """Return the last overlay commit from base to head that changed one of the
    files or directories in paths."""
    return overlay_git("--literal-pathspecs", "log", "-1", "--format=%H", f"{base}..{head}", "--",
                       *paths).strip()


def overlay_new_dirs(base, head):
    """Return the package directories that the overlay added from commit base
    to head: category/package with an ebuild, or the ehooks directory of a
    package."""
    out = overlay_git("diff", "--name-only", "--diff-filter=A", "-z", base, head)
    dirs = set()
    for path in filter(None, out.split("\0")):
        parts = path.split("/")
        if parts[0] == "ehooks" and len(parts) >= 4:
            dirs.add("/".join(parts[:3]))
        elif len(parts) == 3 and parts[2].endswith(".ebuild"):
            dirs.add("/".join(parts[:2]))
    return sorted(d for d in dirs if subprocess.run(
        ["git", "-c", "safe.directory=*", "-C", overlay_dir(), "cat-file", "-e", f"{base}:{d}"],
        capture_output=True).returncode)


def overlay_pkg_dir(path):
    """Return the package directory of an overlay file, ehooks/<category>/<name>
    or <category>/<name> (a category has a hyphen, unlike docs, eclass,
    metadata and profiles), or None."""
    parts = path.split("/")
    if parts[0] == "ehooks" and len(parts) >= 4:
        return "/".join(parts[:3])
    if len(parts) >= 3 and "-" in parts[0]:
        return "/".join(parts[:2])
    return None


def overlay_drift(ported, pkgs):
    """Return the overlay changes that may need a change of the ports: the
    changes of the ebuilds, ehooks and eclasses that they follow since they
    were last checked, the new packages of the overlay that no port follows,
    and the changes of the others. Each item has the overlay commit that /ported
    records (value) and the last commit that changed its files (last_change),
    which notify_new announces."""
    head = overlay_head()
    drift = {}
    followed = {name: follow_patterns(pkg) for name, pkg in pkgs.items()}
    followed = {name: patterns for name, patterns in followed.items() if patterns}
    followed["eclass"] = [re.compile(r"eclass/")]
    by_base = {}
    for name in followed:
        by_base.setdefault(ported.get(name, PORTED_BASE), []).append(name)
    for base, names in sorted(by_base.items()):
        if base == head:
            continue
        files, renames, url = overlay_changes(base, head)
        for name in sorted(names):
            changed = [f for f in files if any(p.match(f) for p in followed[name])]
            if not changed:
                continue
            number, links = file_links(changed, renames, url)
            count = f"{number} file" + ("s" if number > 1 else "")
            drift[name] = {"value": head, "text": f"{count} since `{base[:7]}`: {links}",
                           "last_change": last_change(base, head, changed)}

    base = ported.get("overlay:new", PORTED_BASE)
    if base != head:
        patterns = [p for name in followed for p in followed[name]]
        new = [d for d in overlay_new_dirs(base, head) if not any(p.match(d + "/") for p in patterns)]
        if new:
            shown = ", ".join(f"`{d}`" for d in new[:10]) + (", …" if len(new) > 10 else "")
            drift["overlay:new"] = {"value": head,
                                    "text": f"packages added since `{base[:7]}` that no port follows: {shown}",
                                    "last_change": last_change(base, head, new)}

    ## Changes of the overlay packages that no port follows, such as the ehooks
    ##  of Shotwell and libadwaita, which have no port: one item to check, like
    ##  the new packages
    base = ported.get("overlay:other", PORTED_BASE)
    if base != head:
        patterns = [p for name in followed for p in followed[name]]
        files, renames, url = overlay_changes(base, head)
        new = set(overlay_new_dirs(base, head))
        dirs = sorted({d for d in map(overlay_pkg_dir, files) if d} - new)
        dirs = [d for d in dirs if not any(p.match(d + "/") for p in patterns)]
        if dirs:
            ## A package links to the diff of its first file: the comparison
            ##  sorts the files by the names that it shows
            links = []
            for d in dirs[:10]:
                paths = [renames.get(f, (f, f))[1] for f in files if overlay_pkg_dir(f) == d]
                first = min((p for p in paths if overlay_pkg_dir(p) == d), default=paths[0])
                links.append(diff_link(f"`{d}`", url, first))
            drift["overlay:other"] = {"value": head,
                                      "text": f"changes since `{base[:7]}` of packages that no port follows: "
                                              + ", ".join(links) + (", …" if len(dirs) > 10 else ""),
                                      "last_change": last_change(base, head,
                                                                 [f for f in files if overlay_pkg_dir(f) in dirs])}
    return drift


def take_over_overlay(state):
    """Take over the overlay items checked with /ported (the overlay commits in
    state["ported"]) from the issue of the series that checked the overlay
    changes last (state["overlay_checked"]), once this series takes its place,
    such as when the former one gets an OVERLAY_REF. Its issue then shows the
    changes since these commits, not those since PORTED_BASE."""
    if state.get("overlay_checked"):
        return
    latest = None
    for series in CONFIG["all_series"]:
        other = load_state(find_issue(series)) if series != CONFIG["series"] else {}
        if other.get("overlay_checked") and (not latest or other["overlay_checked"] > latest["overlay_checked"]):
            latest = other
    if latest:
        state["ported"].update({key: value for key, value in latest["ported"].items()
                                if key != "ubuntu-unity-meta" and not key.startswith("archive:")})


def check_drift(state, pkgs):
    """Find what may need a change of the ports: the overlay changes (see
    overlay_drift), only in the issue of CONFIG["overlay_series"], so that two
    issues do not show the same items; a new version of the seeds of Ubuntu
    Unity (ubuntu-unity-meta), a source of the archive with the name of a
    derived source, and a source from an older series that is back in the
    series (not for a derived source, such as unity-docs from the ubuntu-docs of
    an older series). Items checked with /ported (state["ported"]) are left out
    until they change again."""
    series = CONFIG["series"]
    ported = state["ported"]
    drift = {}
    if series == CONFIG.get("overlay_series"):
        take_over_overlay(state)
        drift = overlay_drift(ported, pkgs)
        state["overlay_checked"] = utc_now()
    elif not CONFIG.get("overlay_series"):
        print("::warning::No series that CI uploads is built from the overlay's master (OVERLAY_REF "
              "empty), so no issue shows the overlay changes.")

    seeds, _ = lp.ubuntu_version("ubuntu-unity-meta", series)
    if seeds:
        checked = ported.setdefault("ubuntu-unity-meta", SEEDS_CHECKED)
        if seeds != checked:
            drift["ubuntu-unity-meta"] = {
                "value": seeds,
                "text": f"`{seeds}` instead of `{checked}`: compare its seeds (desktop, "
                        "desktop-recommends) with `g-unity7-desktop`"}

    for name, pkg in sorted(pkgs.items()):
        found = []
        if pkg["derived"]:
            version, _ = lp.ubuntu_version(pkg["source"], series)
            if version:
                found.append(f"Ubuntu has a source `{pkg['source']}` (`{version}`), the name of this derived source")
        if pkg["older"] and not pkg["derived"]:
            version, _ = lp.ubuntu_version(pkg["ubuntu_src"], series)
            if version:
                found.append(f"{series} has `{pkg['ubuntu_src']}` again (`{version}`), UBUNTU_SERIES may go")
        key = f"archive:{name}"
        value = "; ".join(found)
        if value and ported.get(key) != value:
            drift[key] = {"value": value, "text": value}
    state["drift"] = drift


def archive_base(pkg):
    """Return the Ubuntu or Debian version that plan.sh builds a port on, or
    None."""
    if pkg.get("debian_suite"):
        version, _ = lp.debian_version(pkg["ubuntu_src"], pkg["debian_suite"].split())
    else:
        version, _ = lp.ubuntu_version(pkg["ubuntu_src"], pkg.get("ubuntu_series") or CONFIG["series"])
    return version


def upstream_of(version):
    """Return the upstream part of a Debian version: without the epoch and the
    Debian revision."""
    return re.sub(r"^\d+:", "", version).rsplit("-", 1)[0]


def mozilla_release(source):
    """Return the newest release of a Mozilla product (MOZILLA_PRODUCTS)."""
    return lp.get(MOZILLA_URL.format(source)).get(MOZILLA_PRODUCTS[source])


def check_behind(state, pkgs):
    """Find the ports whose staging version is older than the Ubuntu or Debian
    version that they are built on, except those that wait for review or were
    rejected with that version, and the Mozilla releases that Debian has not
    packaged (state["mozilla"]), only in the issue of the first series that CI
    uploads: they do not depend on the series. An item keeps the time when it
    was first found. Drop the up-to-date entries whose version staging no
    longer has, which plan.sh does not use."""
    mozilla_issue = CONFIG["series"] == CONFIG["all_series"][0]
    staging = lp.ppa_sources(CONFIG["staging"], CONFIG["series"])
    for name in list(state["uptodate"]):
        current = staging.get(pkgs.get(name, {}).get("source", name))
        if not current or current["version"] != state["uptodate"][name]["version"]:
            del state["uptodate"][name]
    behind, mozilla = {}, {}
    for name, pkg in sorted(pkgs.items()):
        current = staging.get(pkg["source"])
        if pkg.get("local") or not pkg.get("ubuntu_src") or not current:
            continue
        base = archive_base(pkg)
        if mozilla_issue and base and pkg.get("debian_suite") and pkg["source"] in MOZILLA_PRODUCTS:
            try:
                release = mozilla_release(pkg["source"])
            except (*LP_ERRORS, ValueError, AttributeError):
                traceback.print_exc()
                release = None
                if name in state["mozilla"]:
                    mozilla[name] = state["mozilla"][name]
            if release and lp.version_cmp(release, upstream_of(base)) > 0:
                mozilla[name] = {"release": release, "debian": base,
                                 "since": state["mozilla"].get(name, {}).get("since") or utc_now()}
        if not base or not newer(base, base_of(current["version"])):
            continue
        if any(state[section].get(name, {}).get("base") == base for section in ("review", "rejected")):
            continue
        behind[name] = {"base": base, "staging": current["version"], "hold": pkg.get("hold", ""),
                        "since": state["behind"].get(name, {}).get("since") or utc_now()}
    state["behind"] = behind
    state["mozilla"] = mozilla


def drift_due(state):
    """Return whether the last check for drift is older than DRIFT_INTERVAL."""
    checked = state.get("drift_checked")
    return not checked or seconds_since(checked) >= DRIFT_INTERVAL


def behind_rows(state):
    """Return the lines about the packages whose last build in ppa.yml failed,
    those that plan.sh could not check, those that are behind Ubuntu or Debian
    for longer than a day, and the Mozilla releases that Debian has not
    packaged after MOZILLA_GRACE."""
    rows = []
    for name, item in sorted(state["failed_builds"].items()):
        run = f"https://github.com/{repo()}/actions/runs/{item['run_id']}"
        rows.append(f"- `{name}`: the build in `ppa.yml` failed ([run]({run})), first on {item['since'][:10]}.")
    for name, item in sorted(state["plan_errors"].items()):
        run = f"https://github.com/{repo()}/actions/runs/{item['run_id']}"
        rows.append(f"- `{name}`: `ppa.yml` could not check it ([run]({run})), first on {item['since'][:10]}: "
                    f"`{item['error']}`")
    for name, item in sorted(state["mozilla"].items()):
        if seconds_since(item["since"]) >= MOZILLA_GRACE:
            rows.append(f"- `{name}`: Mozilla released `{item['release']}` (found on {item['since'][:10]}), "
                        f"Debian has `{item['debian']}`.")
    for name, item in sorted(state["behind"].items()):
        if name in state["failed_builds"] or seconds_since(item["since"]) < DRIFT_INTERVAL:
            continue
        held = f" `HOLD`: {item['hold']}" if item.get("hold") else ""
        rows.append(f"- `{name}`: `{item['base']}` since {item['since'][:10]}, staging has "
                    f"`{item['staging']}`.{held}")
    return rows


def last_commit_time():
    """Return the time of the last commit of the repository checkout, or None."""
    out = subprocess.run(["git", "-c", "safe.directory=*", "-C", REPO_ROOT, "log", "-1", "--format=%ct"],
                         capture_output=True, text=True).stdout.strip()
    return int(out) if out.isdigit() else None


## Downloads from the main PPA.

def install_jobs(since):
    """Return the start times, since the time since and oldest first, of the
    jobs of install.yml that installed from the main PPA for the series of the
    issue: the successful ones, of all attempts of each run. A failed job is
    left out, as apt may have stopped before it downloaded anything."""
    runs, page = [], 1
    while True:
        found = github("GET", f"/repos/{repo()}/actions/workflows/{INSTALL_WORKFLOW}/runs"
                              f"?created=%3E%3D{since[:10]}&per_page=100&page={page}")["workflow_runs"]
        runs += found
        if len(found) < 100:
            break
        page += 1
    starts = []
    for run in runs:
        for job in github("GET", f"/repos/{repo()}/actions/runs/{run['id']}/jobs?filter=all&per_page=100")["jobs"]:
            match = INSTALL_JOB_RE.fullmatch(job["name"])
            if (match and (match["series"] or CONFIG["all_series"][0]) == CONFIG["series"]
                    and job["conclusion"] == "success" and job["started_at"] >= since):
                starts.append(job["started_at"])
    return sorted(starts)


def download_rows(versions, installs, today):
    """Return the rows of the downloads table, from the versions of
    lp.download_counts and the start times of install_jobs, and the day of the
    last counted download. A job downloaded the newest version published before
    it started. Launchpad counts the downloads with a delay, so a job is
    subtracted only up to the last day with a counted download: every job
    downloads the metapackage."""
    last_day = max((day for v in versions for day, count in v["daily"].items() if count), default="")
    first_recent = (datetime.date.fromisoformat(today)
                    - datetime.timedelta(days=DOWNLOADS_DAYS - 1)).isoformat()
    rows, next_published = [], None
    for v in versions:
        jobs = [t for t in installs
                if v["published"] <= t and (next_published is None or t < next_published) and t[:10] <= last_day]
        downloads = sum(v["daily"].values())
        recent = sum(count for day, count in v["daily"].items() if day >= first_recent)
        recent_jobs = sum(t[:10] >= first_recent for t in jobs)
        rows.append({"version": v["version"], "published": v["published"][:10], "downloads": downloads,
                     "install": len(jobs), "others": max(downloads - len(jobs), 0),
                     "recent": max(recent - recent_jobs, 0)})
        next_published = v["published"]
    return rows, last_day


def check_downloads(state):
    """Record the downloads of DOWNLOADS_PACKAGE from the main PPA for the
    series of the issue (download_rows)."""
    versions = lp.download_counts(CONFIG["main"], DOWNLOADS_PACKAGE, CONFIG["series"], DOWNLOADS_VERSIONS)
    installs = install_jobs(versions[-1]["published"]) if versions else []
    now = utc_now()
    rows, last_day = download_rows(versions, installs, now[:10])
    state["downloads"] = {"rows": rows, "last_day": last_day, "checked": now}


def downloads_due(state):
    """Return whether the last check of the downloads is older than
    DRIFT_INTERVAL."""
    checked = state["downloads"].get("checked")
    return not checked or seconds_since(checked) >= DRIFT_INTERVAL


## The issue body.

def shorten(text, size):
    """Return text, or if it is longer than size, its start up to the last whole
    name (before ", " or "; ") with an ellipsis. A size of None keeps the text."""
    if size is None or len(text) <= size:
        return text
    cut = max(text.rfind(", ", 0, size), text.rfind("; ", 0, size))
    return (text[:cut + 1] if cut > 0 else text[:size]) + " …"


def render(state, pkgs=None, short=False):
    """Return the issue body: the state and the tables. short shortens the long
    texts of the Reason and Changes columns (see save)."""
    size = SHORT_TEXT if short else None
    out = [f"<!-- g-unity7-state\n{encode_state(state)}\n-->", ""]
    out += ["G Unity⁷ packages waiting for the owner's decision. The `review.yml` workflow "
            "updates the tables a few times a day and after each command. Give commands in "
            "comments.", ""]
    if short:
        out += ["**Shortened:** in full, the issue would be longer than GitHub allows, so the long "
                "texts of the Reason and Changes columns end with “…”.", ""]

    if state["foreign"]:
        owner, name = CONFIG["main"].split("/")
        out += ["## ⚠️ Not copied from staging", "",
                f"`ppa:{CONFIG['main']}` has versions that `/promote` did not copy from "
                f"`ppa:{CONFIG['staging']}`: an upload signed with the key of the `launchpad` "
                "environment, or a copy from another archive. unattended-upgrades installs them on the "
                "users' systems. Delete them on "
                f"[Launchpad](https://launchpad.net/~{owner}/+archive/ubuntu/{name}/+delete-packages). "
                "If you did not put them there, also replace the signing key and `LP_CREDENTIALS`.", "",
                "| Package | Version | Series | Status | Created | Copied from |", "|---|---|---|---|---|---|"]
        for _, s in sorted(state["foreign"].items()):
            out.append(f"| `{s['source']}` | `{s['version']}` | {s['series']} | {s['status']} | "
                       f"{s['created'][:16].replace('T', ' ')} | {s['copied_from'] or 'upload'} |")
        out.append("")

    if os.environ.get("STAGING_FROZEN"):
        out += [f"**Staging is frozen** (`STAGING_FROZEN`: {os.environ['STAGING_FROZEN']}): `ppa.yml` "
                "uploads nothing by itself, every build waits here for review.", ""]
    out += ["## Review before upload", ""]
    if state["review"]:
        out += ["| Package | Version | Reason | Review |", "|---|---|---|---|"]
        for name, r in sorted(state["review"].items()):
            run = f"https://github.com/{repo()}/actions/runs/{r['run_id']}"
            out.append(f"| `{name}` | `{r['version']}` | {shorten(r['reason'], size)} | "
                       f"[run summary]({run}) · artifact `{r['artifact']}` |")
        out += ["", "`/upload` uploads all of them to staging, and `/upload <package>…` only the "
                "given ones; `<package>=<version>` uploads only that version. `/reject <package>…` drops "
                "the version.", ""]
    else:
        out += ["Nothing is waiting.", ""]

    out += ["## Waiting for promotion", ""]
    waiting = waiting_groups(state, pkgs or {})
    if state["promote"]:
        ## One table per group. Versions do not wrap, and a single version
        ##  column leaves room for the package and its changes
        groups = {}
        for name, r in state["promote"].items():
            groups.setdefault(r["group"], []).append(name)
        for group in sorted(groups, key=lambda g: g or "~"):
            out += [f"### Group `{group}`" if group else "### Without a group", ""]
            if group in waiting:
                out += [f"Still waiting for review in this group: {', '.join(f'`{n}`' for n in waiting[group])}.", ""]
            out += ["| Package | Staging<br>Main PPA | Build | Changes |", "|---|---|---|---|"]
            for name in sorted(groups[group]):
                r = state["promote"][name]
                lock = " 🔒" if r["security"] else ""
                main = f"`{r['main']}`" if r["main"] else "–"
                out.append(f"| `{name}`{lock} | `{r['staging']}`<br>{main} | "
                           f"{STATE_ICONS[r['state']]} | {shorten(r['changes'], size)} |")
            out.append("")
        out += ["✅ built and published, ⏳ building, ❌ failed, 🔒 security fixes (the changelog "
                "names a CVE or a Mozilla security advisory since the version in the main PPA). "
                "`/promote` copies the ✅ versions to the main PPA, a group only when all its "
                "members are ✅ and none waits for review, in the order desktop, mozilla, then the "
                "packages without a group. `/promote <package>…` copies only the given ones, "
                "`--force` also from an incomplete group, and `--dry-run` only shows what it would "
                "copy.", ""]
        if state["stale"]:
            out += [f"Launchpad did not answer for {len(state['stale'])} packages. "
                    "Their rows are from the last update.", ""]
        failed = [(n, r) for n, r in sorted(state["promote"].items()) if r["state"] == "failed"]
        if failed:
            out += ["### Failed builds", ""]
            for name, r in failed:
                logs = ", ".join(f"[{b['arch_tag']}: {b['buildstate']}]({b['web_link']})"
                                 for b in r["builds"])
                out.append(f"- `{name}` `{r['staging']}`: {logs}. "
                           f"Retry: `/retry {r['source']} {r['staging']}`")
            out.append("")
        out += ["<details><summary>Testing in a VM before promotion</summary>", "",
                "```sh", f"sudo add-apt-repository ppa:{CONFIG['staging']}",
                "sudo apt full-upgrade", "# test", "sudo apt install ppa-purge",
                f"sudo ppa-purge ppa:{CONFIG['staging']}", "```", "</details>", ""]
    else:
        out += ["Nothing is waiting.", ""]

    out += ["## Behind Ubuntu and Debian", ""]
    rows = behind_rows(state)
    if rows:
        out += rows + ["", "`ppa.yml` builds a new Ubuntu or Debian version on the next day. These "
                       "packages are still behind after a day, or their last build failed. Check "
                       "the run log, `HOLD` in `package.sh`, or the port.", ""]
    else:
        out += ["Nothing is behind.", ""]

    out += ["## Overlay and archive changes to check", ""]
    if state["drift"]:
        for name, item in sorted(state["drift"].items()):
            out.append(f"- `{name}`: {item['text']}")
        out += ["", "After checking an item, and changing the port if needed, `/ported <name>…` "
                "records it; `/ported all` records all of them.", ""]
    else:
        out += ["Nothing to check.", ""]

    if state["inactive_days"] >= INACTIVE_DAYS:
        out += ["## Scheduled workflows", "",
                f"The last commit is {state['inactive_days']} days old. GitHub disables the "
                "scheduled workflows of a public repository after 60 days without activity. Push "
                "a commit to keep `ppa.yml` and `review.yml` running.", ""]

    ## Last, so that a body too long loses it first
    downloads = state["downloads"]
    if downloads.get("checked"):
        out += ["## Downloads from the main PPA", ""]
        if downloads["rows"]:
            out += [f"| `{DOWNLOADS_PACKAGE}` | In the main PPA since | Downloads | `{INSTALL_WORKFLOW}` | "
                    f"Others | Others, last {DOWNLOADS_DAYS} days |", "|---|---|---|---|---|---|"]
            out += [f"| `{r['version']}` | {r['published']} | {r['downloads']} | {r['install']} | "
                    f"{r['others']} | {r['recent']} |" for r in downloads["rows"]]
            last = (f"the last counted one is from {downloads['last_day']}" if downloads["last_day"]
                    else "none is counted yet")
            out += ["", "Each system downloads a new version of the metapackage once, when it installs it "
                    "or upgrades to it, so Others of the newest version is about the number of systems "
                    f"that use it. The successful jobs of `{INSTALL_WORKFLOW}` install from the main PPA "
                    "once a week and when it is started by hand; tests in a VM are among the others. "
                    f"Launchpad counts the downloads by day: {last}, checked {downloads['checked'][:10]}.", ""]
        else:
            out += [f"The main PPA has no `{DOWNLOADS_PACKAGE}` for this series yet.", ""]
    return "\n".join(out)


def cut_body(body):
    """Return the start of an issue body that fits BODY_MAX: the whole state and
    whole lines, with an open code block and details closed, and a note that the
    rest is left out."""
    note = ("**The issue ends here:** the rest would make it longer than GitHub allows. "
            "The comments announce each new item.")
    lines = body.split("\n")
    budget = BODY_MAX - len(note) - 20
    size = keep = 0
    while keep < len(lines) and size + len(lines[keep]) + 1 <= budget:
        size += len(lines[keep]) + 1
        keep += 1
    if keep <= lines.index("-->"):
        sys.exit(f"approve.py: the state alone is longer than {BODY_MAX} characters, the issue body "
                 "cannot keep it")
    out = lines[:keep]
    if sum(line.startswith("```") for line in out) % 2:
        out.append("```")
    out += ["</details>"] * sum(line.count("<details>") - line.count("</details>") for line in out)
    return "\n".join(out + ["", note])


def save(issue, state, pkgs=None):
    """Write the state to the issue, and create, close or reopen it. A body
    longer than BODY_MAX gets shorter texts in its tables, and if that is not
    enough, loses its last lines; the state stays whole."""
    body = render(state, pkgs)
    if len(body) > BODY_MAX:
        full = len(body)
        body = render(state, pkgs, short=True)
        if len(body) > BODY_MAX:
            body = cut_body(body)
        print(f"::warning::The issue body would have {full} characters, more than GitHub allows; "
              f"it is shortened to {len(body)}.")
    waiting = bool(state["review"] or state["promote"] or state["drift"] or behind_rows(state)
                   or state["foreign"] or state["inactive_days"] >= INACTIVE_DAYS)
    title = f"{TITLE}: Ubuntu {CONFIG['version']}"
    label = SERIES_LABEL.format(CONFIG["series"])
    if not issue:
        if not waiting:
            return None
        ensure_label(label)
        issue = github("POST", f"/repos/{repo()}/issues",
                       {"title": title, "body": body, "labels": [LABEL, label]})
        protect(issue)
        return issue
    update = {"title": title, "body": body, "state": "open" if waiting else "closed"}
    ## The issue from the time with one series gets the series label
    if label not in label_names(issue):
        ensure_label(label)
        update["labels"] = sorted(label_names(issue) | {LABEL, label})
    return github("PATCH", f"/repos/{repo()}/issues/{issue['number']}", update)


def graphql(query, **variables):
    """Return the data of a GraphQL query of GitHub. The errors in its answer
    raise ValueError."""
    answer = github("POST", "https://api.github.com/graphql", {"query": query, "variables": variables}) or {}
    if answer.get("errors"):
        raise ValueError("; ".join(e.get("message") or str(e) for e in answer["errors"]))
    return answer.get("data") or {}


def protect(issue):
    """Lock a new approval issue, so that only the collaborators and the bot can
    comment on it (the bot can also edit a locked issue), and pin it above the
    issue list. The workflow token can do both. A failure only gives a warning:
    the issue works without them, and the owner can do it by hand."""
    number = issue["number"]
    try:
        github("PUT", f"/repos/{repo()}/issues/{number}/lock")
    except GITHUB_ERRORS as error:
        print(f"::warning::Locking issue #{number} failed ({error}). Lock it by hand: gh issue lock {number}")
    try:
        graphql("mutation($id: ID!) { pinIssue(input: {issueId: $id}) { issue { number } } }",
                id=issue.get("node_id"))
    except GITHUB_ERRORS as error:
        print(f"::warning::Pinning issue #{number} failed ({error}). A repository can pin three issues; "
              f"unpin another one and pin this one by hand: gh issue pin {number}")


def dropped_series(labels):
    """Return the series in the labels of an approval issue that config.sh no
    longer uploads. Another issue, an issue without a series label (that of the
    first series from the time with one series) and the issue of an uploaded
    series give an empty set."""
    prefix = SERIES_LABEL.format("")
    series = {n[len(prefix):] for n in labels if n.startswith(prefix)}
    if LABEL not in labels or series & set(CONFIG["all_series"]):
        return set()
    return series


def retire_dropped():
    """Close and unpin the approval issues of the series that config.sh no
    longer uploads, such as a series after the end of its support: nothing
    updates them any more, and a repository can pin only three issues. Other
    issues stay as they are. A failure only gives a warning; the next daily
    check tries again."""
    try:
        for issue in github("GET", f"/repos/{repo()}/issues?labels={LABEL}&state=open&per_page=100"):
            series = dropped_series(label_names(issue))
            if series and "pull_request" not in issue:
                github("PATCH", f"/repos/{repo()}/issues/{issue['number']}", {"state": "closed"})
                print(f"Closed issue #{issue['number']} of {', '.join(sorted(series))}, which config.sh "
                      "no longer uploads.")
    except (*GITHUB_ERRORS, KeyError, TypeError) as error:
        print(f"::warning::Closing the issues of the dropped series failed ({error}).")
    owner, name = repo().split("/")
    try:
        data = graphql("query($owner: String!, $name: String!) { repository(owner: $owner, name: $name) "
                       "{ pinnedIssues(first: 3) { nodes { issue { id number labels(first: 20) "
                       "{ nodes { name } } } } } } }", owner=owner, name=name)
        for node in data["repository"]["pinnedIssues"]["nodes"]:
            issue = node["issue"]
            series = dropped_series({label["name"] for label in issue["labels"]["nodes"]})
            if series:
                graphql("mutation($id: ID!) { unpinIssue(input: {issueId: $id}) { issue { number } } }",
                        id=issue["id"])
                print(f"Unpinned issue #{issue['number']} of {', '.join(sorted(series))}, which config.sh "
                      "no longer uploads.")
    except (*GITHUB_ERRORS, KeyError, TypeError) as error:
        print(f"::warning::Unpinning the issues of the dropped series failed ({error}).")


def notices(state):
    """Return the items that the owner should see, {key: (value, line)}: the
    versions for review and promotion, and the items to check (failed builds,
    packages that plan.sh could not check, packages behind Ubuntu, Debian or
    Mozilla as the issue shows them, overlay and archive changes)."""
    versions, checks = {}, {}
    for section in ("review", "promote"):
        for name, r in state[section].items():
            version = r.get("version") or r.get("staging")
            where = "for review" if section == "review" else "for promotion"
            versions[f"{section}:{name}"] = (version, f"- `{name}` `{version}` {where}"
                                             + (" 🔒" if r.get("security") else ""))
    for name, item in state["failed_builds"].items():
        checks[f"failed:{name}"] = (item["run_id"], f"- `{name}`: the build in `ppa.yml` failed.")
    for name, item in state["plan_errors"].items():
        checks[f"plan:{name}"] = (item["since"], f"- `{name}`: `ppa.yml` could not check it.")
    for name, item in state["behind"].items():
        if name not in state["failed_builds"] and seconds_since(item["since"]) >= DRIFT_INTERVAL:
            checks[f"behind:{name}"] = (item["base"], f"- `{name}`: staging is behind `{item['base']}`.")
    for name, item in state["mozilla"].items():
        if seconds_since(item["since"]) >= MOZILLA_GRACE:
            checks[f"mozilla:{name}"] = (item["release"], f"- `{name}`: Mozilla released `{item['release']}`, "
                                                          "Debian has not packaged it.")
    ## An overlay item comes again with a new change of its files, not with each
    ##  overlay commit
    for name, item in state["drift"].items():
        checks[f"drift:{name}"] = (item.get("last_change", item["value"]),
                                   f"- `{name}`: an overlay or archive change to check.")
    return versions, checks


def notify_new(issue, state, commit_time=None):
    """Comment on the versions and the items to check that appeared since the
    last refresh, and once when the last commit gets old. The first refresh
    that knows the items to check records them without a comment."""
    versions, checks = notices(state)
    ## Versions in the main PPA that /promote did not copy, also on the first
    ##  refresh
    alerts = {f"foreign:{key}": (s["created"], f"- `{s['source']}` `{s['version']}` ({s['series']})")
              for key, s in state["foreign"].items()}
    seen = state["seen"]
    new_versions = [line for key, (value, line) in sorted(versions.items()) if seen.get(key) != value]
    new_checks = [line for key, (value, line) in sorted(checks.items()) if seen.get(key) != value]
    new_alerts = [line for key, (value, line) in sorted(alerts.items()) if seen.get(key) != value]
    if not state.get("checks_seen"):
        new_checks = []
        state["checks_seen"] = True
    state["seen"] = {key: value for key, (value, _) in {**versions, **checks, **alerts}.items()}
    if new_alerts and issue:
        comment(issue, f"⚠️ In `ppa:{CONFIG['main']}`, but `/promote` did not copy them from staging "
                       "(see the issue):\n" + "\n".join(new_alerts))
    if new_versions and issue:
        comment(issue, "New versions:\n" + "\n".join(new_versions))
    if new_checks and issue:
        comment(issue, "New items to check (see the issue):\n" + "\n".join(new_checks))
    if issue and state["inactive_days"] >= INACTIVE_DAYS and state.get("inactive_warned") != commit_time:
        comment(issue, f"The last commit is {state['inactive_days']} days old. GitHub disables the "
                       "scheduled workflows after 60 days without activity. Push a commit to keep "
                       "them running.")
        state["inactive_warned"] = commit_time


def refresh(issue, state, pkgs=None, check=False, downloads=False):
    """Update the issue. The checks for overlay and archive changes and for the
    packages behind run once a day (DRIFT_INTERVAL), or now with check. With
    downloads, the check of the downloads from the main PPA as well; only the
    refresh job of review.yml may read the runs of install.yml."""
    pkgs = pkgs or packages()
    state["promote"], state["stale"] = promote_rows(pkgs, state["promote"])
    check_main(state)
    ## A build that failed is retried every day, except for a held package
    for section in ("failed_builds", "plan_errors"):
        for name in list(state[section]):
            if name not in pkgs or pkgs[name].get("hold"):
                del state[section][name]
    ## One check failing does not stop the other; both run again at the next
    ##  refresh until both succeed
    if check or drift_due(state):
        ## The first series also closes and unpins the issues of the dropped
        ##  series
        if CONFIG["series"] == CONFIG["all_series"][0]:
            retire_dropped()
        checked = True
        for daily_check, what in ((check_drift, "overlay and archive changes"),
                                  (check_behind, "packages behind Ubuntu, Debian and Mozilla")):
            try:
                daily_check(state, pkgs)
            except (*LP_ERRORS, subprocess.CalledProcessError, ValueError):
                traceback.print_exc()
                print(f"::warning::The check for {what} failed. Its section keeps the items of the last check.")
                checked = False
        if checked:
            state["drift_checked"] = utc_now()
    ## Tried again at the next refresh until it succeeds, without the checks
    ##  above
    if downloads and (check or downloads_due(state)):
        try:
            check_downloads(state)
        except (*LP_ERRORS, *GITHUB_ERRORS):
            traceback.print_exc()
            print("::warning::The check of the downloads from the main PPA failed. Its section keeps the "
                  "counts of the last check.")
    if state["stale"]:
        print(f"::warning::Launchpad gave no state for {len(state['stale'])} packages. "
              "They keep their rows from the last update.")
    commit_time = last_commit_time()
    state["inactive_days"] = int((time.time() - commit_time) // 86400) if commit_time else 0
    issue = save(issue, state, pkgs)
    notify_new(issue, state, commit_time)
    return save(issue, state, pkgs)


## Commands.

def read_result(path):
    result = {}
    with open(path) as f:
        for line in f:
            key, _, value = line.rstrip("\n").partition("=")
            result[key] = value
    return result


def build_conclusions(run_id):
    """Return the conclusion of the build job of each package of the series in a
    ppa.yml run (BUILD_JOB)."""
    pattern = re.compile(BUILD_JOB.format(series=re.escape(CONFIG["series"]), package="(.+)"))
    conclusions, page = {}, 1
    while True:
        data = github("GET", f"/repos/{repo()}/actions/runs/{run_id}/jobs?per_page=100&page={page}")
        for job in data["jobs"]:
            match = pattern.fullmatch(job["name"])
            if match:
                conclusions[match.group(1)] = job["conclusion"]
        if len(data["jobs"]) < 100:
            return conclusions
        page += 1


def first_version_reason(result, patches):
    """Describe the first version of a source in the series (result.env)
    against the newest staging version of another series, whose patches the
    owner has reviewed. build-source.sh uploads it without review when it has
    the same fingerprint."""
    for series in CONFIG["all_series"]:
        other = lp.ppa_latest(result["SOURCE"], CONFIG["staging"], series) if series != CONFIG["series"] else {}
        if not other:
            continue
        if other.get("fingerprint") == result.get("FINGERPRINT"):
            changes = "the same patches"
        else:
            changes = describe_changes(patches, other.get("patches")) or "change outside the patches"
        return f"new in {CONFIG['series']}, against `{other['version']}` of {series}: {changes}"
    return "new package"


def cmd_add_review(args):
    """Record the builds of a ppa.yml run: the planned packages whose build job
    failed (--planned), the packages that plan.sh could not check (--plan), the
    versions that were uploaded (--uploaded, whose input plan.sh then knows
    without the changelog), and the built versions that need review (build
    directories). A build that found the staging version up to date (the same
    fingerprint, but another input hash, such as after a comment change in
    package.sh) is only remembered, so that plan.sh does not build it again
    every day. The issue is updated when staging lists the uploaded versions
    (wait_for_staging)."""
    issue = find_issue()
    state = load_state(issue)
    if args.plan:
        plan = json.loads(args.plan)
        for name in plan.get("checked", []):
            state["plan_errors"].pop(name, None)
        for name, error in plan.get("errors", {}).items():
            since = state["plan_errors"].get(name, {}).get("since") or utc_now()
            state["plan_errors"][name] = {"run_id": args.run_id, "since": since, "error": error}
    uploaded = {}
    for directory in args.uploaded or []:
        name = os.path.basename(directory.rstrip("/"))
        result = read_result(os.path.join(directory, "result.env"))
        state["uptodate"][name] = {
            "version": result["VERSION"],
            "base": result.get("BASE") or base_of(result["VERSION"]),
            "input": result["INPUT"],
        }
        uploaded[name] = (result["SOURCE"], result["VERSION"])
    planned = json.loads(args.planned) if args.planned else []
    if planned:
        conclusions = build_conclusions(args.run_id)
        for name in planned:
            if conclusions.get(name) in ("failure", "timed_out"):
                since = state["failed_builds"].get(name, {}).get("since") or utc_now()
                state["failed_builds"][name] = {"run_id": args.run_id, "since": since}
            elif conclusions.get(name) == "success":
                state["failed_builds"].pop(name, None)
    ## A failed build no longer matters when plan.sh finds the staging version
    ##  up to date and does not build the package, such as after the change that
    ##  broke the build was reverted
    if args.plan:
        for name in json.loads(args.plan).get("checked", []):
            if name not in planned:
                state["failed_builds"].pop(name, None)
    for directory in args.dirs:
        name = os.path.basename(directory.rstrip("/"))
        result = read_result(os.path.join(directory, "result.env"))
        if result.get("STATUS") == "uptodate":
            state["uptodate"][name] = {
                "version": result["VERSION"],
                "base": result.get("BASE") or base_of(result["VERSION"]),
                "input": result["INPUT"],
            }
            ## A version that waits for review was built from another input
            state["review"].pop(name, None)
            continue
        state["uptodate"].pop(name, None)
        with open(os.path.join(directory, "patches.txt")) as f:
            new = dict(line.split(" ", 1) for line in f.read().split("\n") if line)
        ## A Launchpad error must not lose the record of the whole run
        try:
            staging = lp.ppa_latest(result["SOURCE"], CONFIG["staging"], CONFIG["series"])
            reason = (describe_changes(new, staging.get("patches")) if staging
                      else first_version_reason(result, new))
            compared = True
        except Exception as error:
            print(f"::warning::{name}: cannot read the staging version from Launchpad: {error}", file=sys.stderr)
            staging, reason = None, f"not compared with staging (Launchpad error: {error.__class__.__name__})"
            compared = False
        ## With STAGING_FROZEN, ppa.yml uploads nothing by itself
        if compared and not result.get("NEEDS_REVIEW"):
            reason = ("the same patches on a new base" if staging else reason) + "; staging is frozen"
        state["review"][name] = {
            "source": result["SOURCE"],
            "version": result["VERSION"],
            "base": result.get("BASE") or base_of(result["VERSION"]),
            "fingerprint": result["FINGERPRINT"],
            "input": result["INPUT"],
            "run_id": args.run_id,
            "artifact": args.artifact_prefix + name,
            "reason": reason or "change outside the patches",
            "added": utc_now(),
        }
        state["rejected"].pop(name, None)
    for name in wait_for_staging(uploaded):
        print(f"::warning::{name}: staging does not list {uploaded[name][1]} yet. "
              "A later update of the issue adds it to the table.", file=sys.stderr)
    refresh(issue, state)


def download_artifact(run_id, name, target):
    """Unpack the artifact of a run into target. The list is asked for that name:
    a ppa.yml run of two series can have more artifacts than fit on one page."""
    artifacts = github("GET", f"/repos/{repo()}/actions/runs/{run_id}/artifacts"
                              f"?name={urllib.parse.quote(name)}&per_page=100")
    for artifact in artifacts["artifacts"]:
        if artifact["name"] == name and not artifact["expired"]:
            data = github("GET", artifact["archive_download_url"], raw=True)
            zipfile.ZipFile(io.BytesIO(data)).extractall(target)
            return True
    return False


def command_time():
    """Return the time of the command: of its comment, or of the creation of the
    run for a command from workflow_dispatch, not when the job started after
    the others of the queue. None outside GitHub Actions. A GitHub error stops
    the command, which would otherwise take versions that the owner did not
    see."""
    path = os.environ.get("GITHUB_EVENT_PATH")
    if not path:
        return None
    try:
        with open(path) as f:
            event = json.load(f)
    except (OSError, ValueError):
        return None
    if event.get("comment"):
        return event["comment"].get("created_at")
    if os.environ.get("GITHUB_EVENT_NAME") == "workflow_dispatch" and os.environ.get("GITHUB_RUN_ID"):
        return github("GET", f"/repos/{repo()}/actions/runs/{os.environ['GITHUB_RUN_ID']}")["created_at"]
    return None


def rebuild_hint(name, force=True):
    """Return the command that builds a version for review again, only in the
    series of the issue: a forced build in another series would only use up a
    version number there."""
    return (f"`gh workflow run ppa.yml -f packages={name} -f series={CONFIG['series']}"
            + (" -f force=true`" if force else "`"))


def wait_for_staging(uploaded):
    """Wait until the staging listing that the table of promotion reads has the
    uploaded versions, {name: (source, version)}, for at most STAGING_WAIT
    seconds. Return the names whose version it does not list yet, all of them
    if Launchpad does not answer."""
    missing = dict(uploaded)
    deadline = time.monotonic() + STAGING_WAIT
    while missing:
        try:
            listed = lp.ppa_sources(CONFIG["staging"], CONFIG["series"])
        except Exception:  # noqa: BLE001 - the uploads are done, and the issue is updated anyway
            traceback.print_exc()
            break
        missing = {name: (source, version) for name, (source, version) in missing.items()
                   if newer(version, listed.get(source, {}).get("version", ""))}
        if not missing or time.monotonic() >= deadline:
            break
        print(f"Staging does not list {', '.join(sorted(missing))} yet. Checking again in {STAGING_POLL} s.",
              file=sys.stderr)
        time.sleep(STAGING_POLL)
    return sorted(missing)


def do_upload(issue, state, names, pkgs, before=None):
    """Upload the given versions, or without names those that were added for
    review before the command (before, see command_time), which the owner could
    see. A name with =<version> uploads only that version, also when the
    command has no time (outside GitHub Actions). Then wait until staging
    lists the uploaded versions (wait_for_staging)."""
    messages = []
    uploaded, lines = {}, {}
    started = time.monotonic()
    if not names:
        names = sorted(n for n, r in state["review"].items() if not before or r.get("added", "") <= before)
        messages += [f"- `{n}`: added for review after the command. Check it and give the command again."
                     for n, r in sorted(state["review"].items()) if before and r.get("added", "") > before]
    for index, item in enumerate(names):
        name, _, wanted = item.partition("=")
        r = state["review"].get(name)
        if not r:
            messages.append(f"- `{name}`: not waiting for review.")
            continue
        if wanted and r["version"] != wanted:
            messages.append(f"- `{name}`: `{r['version']}` is waiting for review, not `{wanted}`. "
                            "Check it and give the command again.")
            continue
        if before and r.get("added", "") > before:
            messages.append(f"- `{name}`: added for review after the command. Check it and give the command again.")
            continue
        if name not in pkgs or pkgs[name]["input"] != r["input"]:
            messages.append(f"- `{name}`: the port or the overlay changed after the review. "
                            f"Build it again ({rebuild_hint(name, force=False)}).")
            continue
        if time.monotonic() - started > UPLOAD_BUDGET:
            messages.append(f"- `{name}`: not uploaded, because the job would run longer than GitHub "
                            "allows. Give the command again.")
            continue
        try:
            staging = lp.ppa_latest(r["source"], CONFIG["staging"], CONFIG["series"])
            if staging and staging["version"] == r["version"]:
                messages.append(f"- `{name}`: staging already has `{staging['version']}`.")
                del state["review"][name]
                continue
            ## Launchpad refuses a lower version, such as after a change of the
            ##  version scheme, until the higher one is deleted
            if staging and not newer(r["version"], staging["version"]):
                messages.append(f"- `{name}`: staging has the higher version `{staging['version']}`. Delete it "
                                f"on Launchpad and give the command again, or drop this one with `/reject {name}`.")
                continue
            with tempfile.TemporaryDirectory() as build_dir:
                target = os.path.join(build_dir, CONFIG["series"], name)
                if not download_artifact(r["run_id"], r["artifact"], target):
                    messages.append(f"- `{name}`: the artifact has expired. Build it again ({rebuild_hint(name)}).")
                    continue
                ## The artifact of the run must be the version that was reviewed
                result = read_result(os.path.join(target, "result.env"))
                differs = [key for key, field in (("VERSION", "version"), ("FINGERPRINT", "fingerprint"),
                                                  ("INPUT", "input")) if result.get(key) != r.get(field)]
                if differs:
                    messages.append(f"- `{name}`: the artifact does not match the reviewed version "
                                    f"({', '.join(differs)}). Build it again ({rebuild_hint(name)}).")
                    continue
                proc = subprocess.run([f"{SCRIPTS}/upload.sh", "--series", CONFIG["series"], name],
                                      env=dict(os.environ, BUILD_DIR=build_dir),
                                      capture_output=True, text=True, timeout=UPLOAD_TIMEOUT)
        except subprocess.TimeoutExpired as e:
            stderr = e.stderr.decode(errors="replace") if isinstance(e.stderr, bytes) else (e.stderr or "")
            messages.append(f"- `{name}`: the upload did not finish within {UPLOAD_TIMEOUT // 60} min:\n"
                            f"```\n{stderr[-1500:]}\n```")
            continue
        except Exception as e:  # noqa: BLE001 - report it and go on with the other packages
            traceback.print_exc()
            messages.append(f"- `{name}`: the upload failed: `{type(e).__name__}: {e}`")
            continue
        sys.stderr.write(proc.stderr)
        if proc.returncode:
            messages.append(f"- `{name}`: the upload failed:\n```\n{proc.stderr[-1500:]}\n```")
            continue
        lines[name] = len(messages)
        messages.append(f"- `{name}` `{r['version']}` uploaded to `ppa:{CONFIG['staging']}`.")
        uploaded[name] = (r["source"], r["version"])
        del state["review"][name]
        ## plan.sh then needs no changelog to know the input of this version
        state["uptodate"][name] = {"version": r["version"], "base": r["base"], "input": r["input"]}
        ## Launchpad refuses uploads that follow each other closely.
        if index < len(names) - 1:
            time.sleep(UPLOAD_PAUSE)
    for name in wait_for_staging(uploaded):
        messages[lines[name]] += (" Staging does not list it yet, so a later update of the issue adds it to "
                                  "the table. Launchpad emails the result of the upload.")
    return messages


def do_reject(state, names):
    messages = []
    for name in names:
        r = state["review"].pop(name, None)
        if not r:
            messages.append(f"- `{name}`: not waiting for review.")
            continue
        state["rejected"][name] = {"base": r["base"], "input": r["input"]}
        messages.append(f"- `{name}` `{r['version']}` dropped. It is offered again after the port or the overlay changes.")
    return messages


def promote_order(names, current):
    """Return the names in the order of the copies: the groups in GROUP_ORDER,
    and in a group first the packages that the others need (GROUP_NEEDS, such
    as gtk+3.0 for Firefox), then the ports, then the own packages, the
    metapackage last."""
    def key(name):
        group = current[name]["group"]
        rank = GROUP_ORDER.index(group) if group in GROUP_ORDER else GROUP_ORDER.index("")
        return (rank, group, name == META, name not in GROUP_NEEDS.get(group, ()),
                name.startswith("g-unity7-"), name)
    return sorted(names, key=key)


def promote_wave(name, group):
    """Return the wave of a copy in its group: 0 for a package that the others
    need (GROUP_NEEDS), 1 for a port, 2 for an own package, 3 for the
    metapackage."""
    if name == META:
        return 3
    if name in GROUP_NEEDS.get(group, ()):
        return 0
    return 2 if name.startswith("g-unity7-") else 1


def unavailable_members(state, pkgs):
    """Return the members of the groups that would be missing or older in the
    main PPA, {name: reason}: those whose last build failed, and those that
    neither PPA has, such as a new port whose first build failed."""
    staging = lp.ppa_sources(CONFIG["staging"], CONFIG["series"])
    main = lp.ppa_sources(CONFIG["main"], CONFIG["series"])
    unavailable = {}
    for name, pkg in pkgs.items():
        if not pkg.get("group") or pkg.get("hold"):
            continue
        if name in state["failed_builds"]:
            unavailable[name] = "its last build failed"
        elif pkg["source"] not in staging and pkg["source"] not in main:
            unavailable[name] = "in neither PPA"
    return unavailable


def do_promote(state, names, force, pkgs, dry_run=False, before=None):
    """Copy the ✅ versions from staging to the main PPA: the given ones, or
    without names those of the table. A version that the table showed only
    after the command (before) is not copied. A group is copied only when each
    member is ✅ with its version in the table, none waits for review, none
    failed its last build and each is in a PPA (--force also copies from an
    incomplete group). A group in GROUP_NEEDS waits for the packages that it
    needs if the main PPA has no version of them. A failed copy stops the rest
    of its group and the packages that need it. With dry_run, nothing is
    copied. If Launchpad does not answer for a package, nothing is copied.
    Without names and with an empty table, the reply says that nothing waits."""
    messages = []
    table = state["promote"]
    if not names and not table:
        return ["- Nothing waits for promotion."]
    ## A ✅ row of the table with the same versions in both PPAs is kept
    ##  without queries, as in the update of the issue: a built and published
    ##  version stays so. Querying the build and the changelog of each package
    ##  again took more than 30 minutes before the first promotion, and one
    ##  HTTP 503 stopped it.
    current, stale = promote_rows(pkgs, table)
    if stale:
        return [f"- Launchpad did not answer for {', '.join(f'`{n}`' for n in stale)}. "
                "Nothing was copied. Give the command again."]
    waiting = waiting_groups(state, pkgs)
    unavailable = unavailable_members(state, pkgs)
    problems = {}
    for name, r in current.items():
        if name not in table:
            problems[name] = "new in staging since the last update of the issue. Check it and give the command again"
        elif table[name]["staging"] != r["staging"]:
            problems[name] = (f"staging now has `{r['staging']}` instead of `{table[name]['staging']}`. "
                              "Check it and give the command again")
        elif before and table[name].get("shown", "") > before:
            problems[name] = "the table showed this version only after the command. Check it and give the command again"
        elif r["state"] != "ok":
            problems[name] = f"the build has not finished ({STATE_ICONS[r['state']]})"
    groups = {}
    for name, r in current.items():
        if r["group"]:
            groups.setdefault(r["group"], []).append(name)
    selected, unexplained = [], set()
    listed = names or sorted(table)
    for name in listed:
        r = current.get(name)
        if not r:
            messages.append(f"- `{name}`: not waiting for promotion.")
            continue
        if name in problems:
            messages.append(f"- `{name}`: {problems[name]}.")
            continue
        ## A member with a problem that the command does not go through, such as
        ##  one that is new in staging since the last update of the issue, gets
        ##  its own line below, also with --force, which leaves it out
        unexplained.update(n for n in groups.get(r["group"], []) if n in problems and n not in listed)
        incomplete = [n for n in sorted(groups.get(r["group"], []))
                      if n in problems or (names and n not in names)]
        incomplete += [f"{n} (waiting for review)" for n in waiting.get(r["group"], [])]
        incomplete += [f"{n} ({why})" for n, why in sorted(unavailable.items())
                       if pkgs[n]["group"] == r["group"] and n not in incomplete]
        if incomplete and not force:
            messages.append(f"- `{name}`: group `{r['group']}` is incomplete "
                            f"({', '.join(incomplete)}). Use `--force` to promote it anyway.")
            continue
        selected.append(name)
    messages += [f"- `{name}`: {problems[name]}." for name in sorted(unexplained)]
    for name in list(selected):
        needed = [n for n in GROUP_NEEDS.get(current[name]["group"], ())
                  if n in current and not current[n]["main"] and n not in selected]
        if needed and not force:
            messages.append(f"- `{name}`: needs {', '.join(f'`{n}`' for n in needed)}, which the main PPA "
                            "does not have yet. Promote it first, or use `--force`.")
            selected.remove(name)
    credentials = os.environ.get("LP_CREDENTIALS_FILE")
    failed, failed_groups = set(), set()

    def fail(name, message):
        messages.append(message)
        failed.add(name)
        if current[name]["group"]:
            failed_groups.add(current[name]["group"])

    ## The copies go in waves: in each group the packages that the others need,
    ##  the ports, the own packages, the metapackage (as promote_order sorts
    ##  them). All copies of a wave are asked for before waiting for them, so
    ##  that users see an incomplete group only briefly.
    waves = []
    for name in promote_order(selected, current):
        key = (current[name]["group"], promote_wave(name, current[name]["group"]))
        if not waves or waves[-1][0] != key:
            waves.append((key, []))
        waves[-1][1].append(name)
    for _, wave in waves:
        asked = []
        for name in wave:
            r = current[name]
            ## A package that is not copied stops the packages that need it too
            if r["group"] and r["group"] in failed_groups:
                fail(name, f"- `{name}`: not copied, because a copy in group `{r['group']}` failed.")
                continue
            missing = [n for n in GROUP_NEEDS.get(r["group"], ()) if n in failed]
            if missing:
                fail(name, f"- `{name}`: not copied, because {', '.join(f'`{n}`' for n in missing)} "
                           "was not copied.")
                continue
            if dry_run:
                messages.append(f"- `{name}` `{r['staging']}` would be copied to `ppa:{CONFIG['main']}`.")
                continue
            proc = subprocess.run([f"{SCRIPTS}/lp_write.py", "--credentials", credentials, "copy",
                                   r["source"], r["staging"], "--from", CONFIG["staging"],
                                   "--to", CONFIG["main"], "--series", CONFIG["series"], "--no-wait"],
                                  capture_output=True, text=True)
            if proc.returncode:
                fail(name, f"- `{name}`: the copy failed:\n```\n{proc.stderr[-1500:]}\n```")
                continue
            asked.append(name)
        if not asked:
            continue
        proc = subprocess.run([f"{SCRIPTS}/lp_write.py", "--credentials", credentials, "wait",
                               *(f"{current[n]['source']}={current[n]['staging']}" for n in asked),
                               "--ppa", CONFIG["main"], "--series", CONFIG["series"]],
                              capture_output=True, text=True)
        statuses = dict(line.split(None, 1) for line in proc.stdout.splitlines() if " " in line)
        for name in asked:
            r = current[name]
            status = statuses.get(r["source"])
            if not status:
                fail(name, f"- `{name}`: the copy did not appear in `ppa:{CONFIG['main']}` in time:"
                           f"\n```\n{proc.stderr[-1500:]}\n```")
                continue
            messages.append(f"- `{name}` `{r['staging']}` copied to `ppa:{CONFIG['main']}`"
                            + (" (Launchpad is publishing it)." if status == "Pending" else "."))
    return messages


def do_ported(state, names):
    """Record that items of the section with overlay and archive changes were
    checked: the overlay commit for a port, an eclass or new packages, the
    version for the seeds and the archive items."""
    messages = []
    if names == ["all"]:
        names = sorted(state["drift"])
    for name in names:
        item = state["drift"].pop(name, None)
        if not item:
            messages.append(f"- `{name}`: nothing to check.")
            continue
        state["ported"][name] = item["value"]
        messages.append(f"- `{name}`: checked (`{item['value'][:40]}`).")
    return messages


def do_retry(source, version):
    proc = subprocess.run([f"{SCRIPTS}/lp_write.py", "--credentials", os.environ.get("LP_CREDENTIALS_FILE"),
                           "retry", source, version, "--ppa", CONFIG["staging"],
                           "--series", CONFIG["series"]], capture_output=True, text=True)
    if proc.returncode:
        return [f"- `{source}` `{version}`: {proc.stderr.strip()[-500:]}"]
    return [f"- `{source}` `{version}`: retrying the build."]


def run_command(issue, state, text):
    """Run the command in a comment and return the reply."""
    line = text.strip().splitlines()[0] if text.strip() else ""
    words = line.split()
    if not words or not words[0].startswith("/"):
        return None
    command, args = words[0], words[1:]
    pkgs = None
    ## Save the issue state and send the reply even if the command fails.
    try:
        pkgs = packages()
        if command == "/upload":
            messages = do_upload(issue, state, args, pkgs, command_time())
        elif command == "/reject" and args:
            messages = do_reject(state, args)
        elif command == "/promote":
            names = [a for a in args if a not in ("--force", "--dry-run")]
            messages = do_promote(state, names, "--force" in args, pkgs, "--dry-run" in args, command_time())
        elif command == "/retry" and len(args) == 2:
            messages = do_retry(*args)
        elif command == "/ported" and args:
            messages = do_ported(state, args)
        else:
            messages = [f"Unknown command `{line}`. See the issue description."]
    except Exception as e:  # noqa: BLE001
        traceback.print_exc()
        messages = [f"The command failed: `{type(e).__name__}: {e}`. See the run log."]
    try:
        refresh(issue, state, pkgs)
    except Exception as e:  # noqa: BLE001 - the reply is sent anyway
        traceback.print_exc()
        messages.append(f"Updating the issue failed: `{type(e).__name__}: {e}`. See the run log.")
    return f"`{line}`\n\n" + "\n".join(messages)


def cmd_comment(args):
    issue = find_issue()
    if not issue:
        sys.exit("approve.py: the approval issue does not exist")
    state = load_state(issue)
    reply = run_command(issue, state, args.text)
    if reply:
        comment(issue, reply)


def cmd_refresh(args):
    issue = find_issue()
    state = load_state(issue)
    refresh(issue, state, check=args.check, downloads=True)
    ## The scheduled run fails, and GitHub sends a notice of it
    if state["foreign"]:
        sys.exit(f"approve.py: ppa:{CONFIG['main']} has versions that /promote did not copy from "
                 "staging; see the issue")


def cmd_state(args):
    print(json.dumps(load_state(find_issue())))


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--series", default="", help="the series of the issue (default: the first one "
                                                     "of SERIES in config.sh)")
    sub = parser.add_subparsers(required=True)

    p = sub.add_parser("refresh", help="update the issue")
    p.add_argument("--check", action="store_true", help="check for overlay and archive changes, for the "
                                                         "packages behind and the downloads from the main "
                                                         "PPA now, not only once a day")
    p.set_defaults(func=cmd_refresh)

    p = sub.add_parser("state", help="print the state JSON of the issue")
    p.set_defaults(func=cmd_state)

    p = sub.add_parser("add-review", help="record the builds of a ppa.yml run: put built versions in "
                                          "the issue for review, and remember the up-to-date ones")
    p.add_argument("--run-id", required=True)
    p.add_argument("--artifact-prefix", default="source-")
    p.add_argument("--planned", help="JSON list of the packages that the run built, whose failed "
                                     "builds the issue shows")
    p.add_argument("--plan", help="JSON of plan.sh --errors: the checked packages and those that "
                                  "could not be checked, which the issue shows")
    p.add_argument("--uploaded", action="append", help="build directory of a version that the run "
                                                      "uploaded (repeatable)")
    p.add_argument("dirs", nargs="*", help="build directories (build/<series>/<package>)")
    p.set_defaults(func=cmd_add_review)

    p = sub.add_parser("comment", help="run the command of a comment")
    p.add_argument("text")
    p.set_defaults(func=cmd_comment)

    args = parser.parse_args()
    if args.series:
        CONFIG.update(config(args.series))
    args.func(args)


if __name__ == "__main__":
    main()
