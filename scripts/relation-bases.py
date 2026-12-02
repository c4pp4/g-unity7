#!/usr/bin/python3 -I
"""Print the relations with a G Unity⁷ version, such as eog (>= 50.3-1a+gu7)
or (<< …+gu7), whose base is not the current base of the port in a series: in
debian/control of the own packages and in package.sh of the ports, with
RELATION_BASES of the series file. The current base is that of the newest
staging version in the series, or, while the series has none, the one that
build-source.sh would build on. Use it when check.sh warns that Ubuntu has
passed a base, and for RELATION_BASES before the first upload of a new series.

Run it in the build container, which has dpkg for the version comparisons:

  scripts/run-local.sh scripts/relation-bases.py [--series <series>]
"""

import argparse
import json
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lp  # noqa: E402

SCRIPTS = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(SCRIPTS)
## A relation with a G Unity⁷ version (TAG), also in the replacement of a sed
##  command (after \1). Relations with a whole version, such as g-unity7-apt-pin
##  (>= 1+gu7.2~), are not about a base.
RELATION_RE = r"(?:(?<=\\1)|(?<![a-z0-9.+\-\\]))([a-z0-9][a-z0-9.+\-]*) \((?:>=|<<) ([^)\s]+)\+TAG\)"


def bash(script, *args):
    """Return the output of a bash script after scripts/lib.sh."""
    return subprocess.run(["bash", "-c", f'source "{SCRIPTS}/lib.sh" && {script}', "bash", *args],
                          check=True, capture_output=True, text=True).stdout


def relations(directory, tag):
    """Return {binary: {base}} of the relations with a G Unity⁷ version in
    debian/control and package.sh of a port or own package."""
    pattern = re.compile(RELATION_RE.replace("TAG", re.escape(tag)))
    found = {}
    for name in ("debian/control", "package.sh"):
        try:
            with open(os.path.join(directory, name), encoding="utf-8") as f:
                lines = f.read().split("\n")
        except FileNotFoundError:
            continue
        for line in lines:
            if line.lstrip().startswith("#"):
                continue
            for binary, base in pattern.findall(line):
                found.setdefault(binary, set()).add(base)
    return found


def relation_bases(package, series):
    """Return RELATION_BASES of the series file of a package, {binary: base}."""
    out = bash('load_package "$1" "$2" >/dev/null && for b in "${!RELATION_BASES[@]}"; do '
               'echo "$b ${RELATION_BASES[$b]}"; done', package, series)
    return dict(line.split(" ", 1) for line in out.split("\n") if line)


def current_base(pkg, series, staging, tag, mark=None):
    """Return (base, where) of a port in a series: that of its newest staging
    version, or the Ubuntu or Debian version that build-source.sh would build
    on, with its mark (version_mark). (None, why) if there is none."""
    mark = mark or (lambda version: bash('version_mark "$1"', version).strip())
    if pkg["source"] in staging:
        version = staging[pkg["source"]]["version"]
        return re.sub(rf"\+{re.escape(tag)}\.\d+~[\d.]+$", "", version), f"staging {series} {version}"
    if pkg.get("local"):
        return None, "own package without a version in staging"
    if pkg.get("debian_suite"):
        version, suite = lp.debian_version(pkg["ubuntu_src"], pkg["debian_suite"].split())
        return (version, f"Debian {suite} {version}") if version else (None, "not in Debian")
    older = pkg.get("ubuntu_series")
    version, pocket = lp.ubuntu_version(pkg["ubuntu_src"], older or series)
    if not version:
        return None, f"{pkg['ubuntu_src']} is not in Ubuntu {older or series}"
    return version + ("" if older else mark(version)), f"Ubuntu {older or series} {version} ({pocket})"


def outdated(series, pkgs, tag, binaries, staging, bases_of=relation_bases, mark=None):
    """Return the relations whose base differs from the current base of their
    port, [(package, binary, base, current, where)], and the notes about the
    relations that cannot be checked."""
    sources = {pkg["source"]: pkg for pkg in pkgs.values()}
    result, notes, cache = [], [], {}
    for name, pkg in sorted(pkgs.items()):
        directory = os.path.join(REPO_ROOT, "local" if pkg.get("local") else "packages", name)
        found = relations(directory, tag)
        if not found:
            continue
        overrides = bases_of(name, series)
        for binary, bases in sorted(found.items()):
            source = binaries.get(binary)
            if source not in sources:
                notes.append(f"{name}: {binary} is not a binary package of a port in staging")
                continue
            if source not in cache:
                cache[source] = current_base(sources[source], series, staging, tag, mark)
            current, where = cache[source]
            if not current:
                notes.append(f"{name}: {binary}: {where}")
                continue
            ## A derived source has binary packages that Ubuntu does not have:
            ##  any base pulls in the G Unity⁷ version
            if sources[source].get("derived"):
                where += "; derived source, which Ubuntu does not have, so the base may stay"
            for base in sorted({overrides[binary]} if binary in overrides else bases):
                if base != current:
                    result.append((name, binary, base, current, where))
    return result, notes


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--series", default="", help="the series (default: the first one of SERIES)")
    args = parser.parse_args()
    first, tag, staging_ppa = bash('echo "${SERIES[0]}"; echo "${VERSION_TAG}"; echo "${PPA_STAGING}"').split()
    series = args.series or first
    pkgs = {p["name"]: p for p in json.loads(subprocess.run(
        [f"{SCRIPTS}/packages.sh", "--series", series], check=True, capture_output=True, text=True).stdout)}
    result, notes = outdated(series, pkgs, tag, lp.ppa_binary_sources(staging_ppa),
                             lp.ppa_sources(staging_ppa, series))
    for note in notes:
        print(f"note: {note}")
    if not result:
        print(f"All relations with a {tag} version have the current bases of {series}.")
        return
    for name, binary, base, current, where in result:
        print(f"{name}: {binary} {base} -> {current} ({where})")
    if series == first:
        print("Change these bases in debian/control or package.sh; the next version of each package has them.")
    else:
        print(f"RELATION_BASES in series/{series}.sh of each package:")
        for name in sorted({r[0] for r in result}):
            entries = " ".join(f"[{binary}]={current}" for n, binary, _, current, _ in result if n == name)
            print(f"  {name}: RELATION_BASES=( {entries} )")


if __name__ == "__main__":
    main()
