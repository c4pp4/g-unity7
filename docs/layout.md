# Layout

```
config.sh                 series (and those only checked), PPAs, version tag
packages/<package>/
  package.sh              the port (see docs/ports.md)
  series/<series>.sh      what differs in one series (optional, see docs/ports.md)
  series/<series>/        Ubuntu variants of overlay patches for one series (they win over patches/)
  patches/                Ubuntu variants of overlay patches (a file with the same name wins;
                          the approval issue reports changes of the overlay patch)
  debian/                 files copied over debian/
scripts/
  build-source.sh         build the source package of one package
  make-review.sh          create debdiff.diff, code.diff and summary.md for a build (for review,
                          also the debian/ files that differ from the version in staging)
  test-build.sh           build binary packages locally from a source package
  run-local.sh            run a script in the Ubuntu build container
  plan.sh                 list packages whose Ubuntu version or input changed
  upload.sh               sign a source package and upload it to staging
  approve.py              manage the approval issues and their commands
  lp.py                   query Launchpad (versions, build states, the debian/ of a PPA version)
  lp_write.py             change Launchpad (copy to the main PPA, retry builds)
  lp_login.py             create Launchpad credentials for lp_write.py (public write access only)
  dep3.py                 convert an overlay patch header to a DEP-3 header
  lib.sh                  functions of the scripts and of package.sh (see docs/ports.md)
  packages.sh             list the packages as JSON for the workflows
  relation-bases.py       print the relations with a G Unity⁷ version whose base is not current
  series.sh               list the series as JSON for the workflows
  deps.txt                packages of the build container
local/<package>/          own packages (package.sh and the whole source)
tests/
  scripts/                unit tests of the scripts (python3 -m unittest discover -s tests/scripts)
  cleanup/                g-unity7-cleanup with dummy packages in Ubuntu containers (run.sh), and unit
                          tests of g-unity7-cleanup and copy-snap-profiles (python3 -m unittest
                          discover -s tests/cleanup)
  staging/                apt simulation (check.sh) and a real installation (install.sh) from a PPA
  switch-series.sh        switch a test container to the series it tests
Containerfile             the build container (Ubuntu 26.10, for the source packages of each series)
docs/                     the documents that the README links to, and its preview image (assets/)
.github/workflows/
  ppa.yml                 run ppa-series.yml for each series that CI uploads, the oldest first
  ppa-series.yml          build the changed packages of a series, upload them or queue them for review
  review.yml              update the approval issues and run their commands
  pr.yml                  check that the patches apply and the sources build, for each series
  tests.yml               the tests above, shellcheck, pyflakes and actionlint
  install.yml             a real installation from both PPAs every week, for each series
```
