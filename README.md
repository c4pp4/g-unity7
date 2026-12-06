# G Unity⁷ Desktop

Ubuntu packages of the Unity7 desktop with the patches from the
[gentoo-unity7](https://github.com/c4pp4/gentoo-unity7) overlay, built for the
`ppa:c4pp4/g-unity7` PPA.

Each package is the latest Ubuntu source with:

- the patches that the overlay ebuild applies (from the overlay's `files/`
  directory),
- the edits that the ebuild makes with `sed` and other commands, as one more
  patch,
- the `debian/` changes that the port needs.

Changes that only matter on Gentoo (libdir, OpenRC, the Portage sandbox, …) are
left out. The patches are taken from the overlay at build time, so a patch
changed in the overlay is included in the next package version automatically.

## Installing

The packages are for amd64.

G Unity⁷ replaces Ubuntu Unity 26.10, and installing it on Ubuntu Unity is the
supported way. On a minimal system, apt also installs packages that G Unity⁷
does not need, such as Nautilus and GNOME Terminal.

On Ubuntu Unity:

```
sudo add-apt-repository ppa:c4pp4/g-unity7
sudo apt install g-unity7-desktop
sudo apt full-upgrade
```

`g-unity7-desktop` installs `g-unity7-apt-pin`, which makes apt prefer the PPA
packages to the Ubuntu ones. `apt install` only upgrades the packages that
`g-unity7-desktop` needs. `apt full-upgrade` upgrades the other installed
packages that G Unity⁷ changes, such as Compiz and GTK 3.

An Ubuntu security update of a package that G Unity⁷ changes arrives with its
rebuild in the PPA. unattended-upgrades installs the updates of the PPA
automatically, like the Ubuntu security updates.

Then run:

```
sudo g-unity7-cleanup
```

It works like Gentoo's `emerge --depclean`. apt keeps the applications that are
already installed and every installed alternative of a relation such as
`vlc | showtime`. It also does not install the first alternative when another
one is installed, for example Evince from `evince | atril | papers` when Atril
is installed. For each `g-unity7-desktop` application with several installed
alternatives, `g-unity7-cleanup` asks which one to keep. The first alternative
is recommended and offered for installation, and you can also install another
one.

If you are coming from Ubuntu Unity, it also removes the packages that G Unity⁷
replaces. The Ubuntu Unity installer marks its applications as manually
installed, so `apt autoremove` never removes them. It also removes
packages of the Ubuntu Unity image that G Unity⁷ does not use: Fcitx 4, which
the installer leaves from the live system, with the KDE Frameworks it pulls in
(G Unity⁷ uses IBus), Kvantum, the Qt style of the installer, and the
libraries of the installer. It removes the
mount units of snap revisions that are not installed, which fail at every
boot, and the configuration files of PulseAudio, which PipeWire replaces
and whose autostart file remains. Other desktops, such as GNOME, are not
removed. `g-unity7-cleanup` shows all changes and asks
before making them. `g-unity7-cleanup --dry-run` only shows them. To keep a
package that it would remove, run `sudo g-unity7-cleanup --keep <package>`.

Ubuntu installs Firefox and Thunderbird as snaps. `g-unity7-cleanup` offers the
PPA packages with Unity's global menu instead, built from the Debian sources:
Firefox with the monthly releases and Thunderbird as the ESR, as Debian
unstable has them. It copies the snap profiles without replacing existing
ones, installs the language packages of the system's languages and removes the
snaps. A snap stays if a newer version used one of its profiles, because
Firefox and Thunderbird do not open such a profile. The Firefox package
catches up with the snap, while the Thunderbird snap has the monthly releases;
`man g-unity7-cleanup` describes how to move its data by hand. If you keep the
snaps, `g-unity7-apt-pin` keeps them too. If the snap is not installed,
`g-unity7-cleanup` offers the PPA package as well. A Firefox or Thunderbird
package from another source, such as Mozilla's APT repository, stays.

Finally, restart the computer:

```
sudo reboot
```

The running session still uses the old versions of Unity, Compiz and GTK 3.
The login screen and services such as PipeWire, which replaces PulseAudio on
Ubuntu Unity, start with the new packages only after a restart.

### Going back to Ubuntu Unity

`ppa-purge` reinstalls the Ubuntu versions of the packages from the PPA and
removes the packages that only the PPA has, such as `g-unity7-desktop`:

```
sudo apt install ppa-purge
sudo ppa-purge ppa:c4pp4/g-unity7
```

Firefox and Thunderbird go back to the Ubuntu packages, which install the
snaps. The files that only the G Unity⁷ packages have in `/etc`, such as their
X session scripts, go with them. The configuration files of `g-unity7-apt-pin`
stay until `sudo apt purge g-unity7-apt-pin`; without the PPA, they change
nothing.

`ppa-purge` does not reinstall the packages that `g-unity7-cleanup` removed.
Reinstall them with the task of Ubuntu Unity, remove the packages that only
G Unity⁷ needed, then restart:

```
sudo apt install ubuntu-unity-desktop
sudo apt autoremove --purge
sudo reboot
```

`apt autoremove` keeps the packages that an installed package depends on,
recommends or suggests. Eye of GNOME, Evince, MATE Terminal and Synaptic
therefore stay: Nemo suggests Eye of GNOME and Evince,
libfile-desktopentry-perl recommends a terminal, and Software Updater and apt
list Synaptic as an alternative and a suggestion. Remove the ones you do not
want:

```
sudo apt purge eog evince mate-terminal synaptic
sudo apt autoremove --purge
```

Before upgrading to the next Ubuntu release, go back to the Ubuntu packages with
`ppa-purge` until the PPA has packages for that release. The upgrade disables
the PPA but keeps its packages, and many of them have the same or a higher
version than the packages of the new release.

## Layout

```
config.sh                 series (and those only checked), PPAs, version tag
packages/<package>/
  package.sh              the port (see below)
  series/<series>.sh      what differs in one series (optional, see below)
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
  lib.sh                  functions of the scripts and of package.sh (see below)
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
.github/workflows/
  ppa.yml                 run ppa-series.yml for each series that CI uploads, the oldest first
  ppa-series.yml          build the changed packages of a series, upload them or queue them for review
  review.yml              update the approval issues and run their commands
  pr.yml                  check that the patches apply and the sources build, for each series
  tests.yml               the tests above, shellcheck, pyflakes and actionlint
  install.yml             a real installation from both PPAs every week, for each series
```

## Ports: `packages/<package>/package.sh`

```bash
OVERLAY_PKG="unity-base/unity"     # ebuild directory in the overlay (or ehooks/<cat>/<pkg>)
UBUNTU_SRC="unity"                 # Ubuntu source package

# Patches from ${OVERLAY_PKG}/files, applied in this order #
PATCHES=(
	fix-dash-preview-thumbnails.patch
)

# debian/ changes, made before the Ubuntu patches are applied #
debian_edit() {
	sed -i -e "s/unity-gtk-module/appmenu-gtk-module/" debian/control || return 1
	grep -Fq "appmenu-gtk-module" debian/control || return 1
}

# Source edits from the ebuild, saved as debian/patches/g-unity7/ebuild-edits.patch #
src_edit() {
	sed -i -e "/preview_width =/{s/770/700/}" unity-shared/PreviewStyle.cpp || return 1
	grep -Fq "const RawPixel preview_width = 700_em;" unity-shared/PreviewStyle.cpp || return 1
}
```

The functions can use `FILESDIR` (the overlay's `files/` directory),
`BRANDING_DIR`, `series` and `series_version` (such as `stonking` and `26.10`),
`ubuntu_version` (the base version, such as `0.76.3-3` of zim, which names its
panel icon differently before 0.77.0), and the functions of `scripts/lib.sh`,
such as:

- `rules_add_target` adds a target to `debian/rules` and fails if the target
  is there already, since make would replace its recipe without a word.
- `prerm_remove_on_downgrade` removes files of G Unity⁷ that dpkg would keep
  when a version without the version tag, such as the Ubuntu one after
  `ppa-purge`, replaces the package.
- `merge_translations` adds the messages that the source lacks from a tarball
  of translations.

For `ehooks/<cat>/<pkg>[:<slot>]`, the build picks the ehooks directory for the
base version the way the overlay does: `firefox-160:rapid` or `firefox-160`
for Firefox 160 if it exists, `firefox:rapid` otherwise. The versioned
directories are part of the input hash.

Optional settings:

- `PATCH_MODE=quilt|direct` overrides the mode chosen from
  `debian/source/format`.
- `GROUP` names packages that are promoted together.
- `OVERLAY_FILES` lists other overlay files the package is made from. They are
  part of its input hash.
- `OVERLAY_FOLLOW` lists other overlay packages whose ebuild changes the
  approval issue reports for the package, such as the indicator and lens
  metapackages for `g-unity7-meta`.
- `SOURCE_NAME` builds a source package derived from `UBUNTU_SRC` under another
  name, such as nemo-engrampa from nemo-fileroller.
- `HOLD` stops building the package and keeps its latest version in the
  staging PPA. Its value says why, such as an overlay patch that does not
  apply to a new version yet.
- `series/<series>.sh` holds what differs in one Ubuntu series, such as a
  patch that only an older series needs. It is loaded after `package.sh` when
  the package is built for that series. `series/<series>/` holds the Ubuntu
  variants of overlay patches for that series, such as a patch rebased on a
  Debian patch that only that series has. They replace the patch of the same
  name in `patches/` and in the overlay. Only the file and the directory of
  the series are part of its input hash. A file or directory for a series that
  `config.sh` does not have stops the build. Own packages in `local/` can have
  a series file too; it is not part of their source package.
- `RELATION_BASES` in a series file gives the base of a port in that series
  for the relations with a G Unity⁷ version in `debian/control`, which are
  written for the first series: `[eog]=50.4-1a` turns `eog (>= 50.3-1a+gu7)`
  and `eog (<< 50.3-1a+gu7)` into `50.4-1a+gu7`. A package without such a
  relation stops the build. Once Ubuntu passes a base, such as with a security
  update, `check.sh` warns about the relation (the pins of `g-unity7-apt-pin`
  still keep the G Unity⁷ version), and the next change of the metapackage
  updates it. `scripts/relation-bases.py [--series <series>]` (in the build
  container) prints the relations whose base is not that of the newest staging
  version of the port, or before the first upload of a series, not the one
  that `build-source.sh` would build on; for a series other than the first, it
  prints the `RELATION_BASES` lines.
- `UBUNTU_SERIES` takes the source from an older Ubuntu release when Ubuntu
  has removed it. `DSC_SHA256` is then the SHA256 of its `.dsc`.
- `DEBIAN_REPLACES` lists the files of `packages/<package>/debian/` that
  replace a file of the Ubuntu source, such as the Qt 6 `debian/control` of
  dee-qt6. Another file of the port that would replace one of the source stops
  the build, so that a file that Ubuntu adds later is not lost unnoticed.
- `DEBIAN_SUITE` takes the source from Debian (`sid`, `experimental`, or both
  separated by a space) instead of the Ubuntu archive, such as Firefox and the
  Thunderbird ESR from sid. The `.dsc` must also have a valid
  signature of a Debian developer.

apt downloads the sources from the Ubuntu or Debian archive with its archive
key, which signs the checksums of every file. The older series of
`UBUNTU_SERIES` are signed only with keys that apt no longer accepts, so their
sources come from Launchpad over HTTPS. The build checks their `.dsc` against
`DSC_SHA256` and the files against the `.dsc`. The changelog records where the
source comes from, the SHA256 of its `.dsc` and, for Debian, the signer. A
build from uncommitted changes says `-dirty` after the commit, and
`upload.sh` refuses it.

Own packages can set `local_prepare()` to create their source from overlay
files.

## Building locally

Rootless podman is enough. The container image is built on the first run.

```sh
scripts/run-local.sh scripts/build-source.sh libunity
scripts/run-local.sh --root scripts/test-build.sh libunity
```

`OVERLAY_DIR` points to the overlay checkout (default: `../gentoo-unity7`).
The result is in `build/<series>/<package>/`: `out/` holds the source package,
`review/` the review, and `result.env` the version and fingerprint. The
unpacked source trees are removed when the build succeeds and kept when it
fails. While they exist, Firefox and Thunderbird need about 17 GB.

To build on another disk, set `BUILD_DIR` or make `build` a symlink;
`run-local.sh` mounts either one in the container. The container's `/tmp` is
a tmpfs, so temporary files, such as the two source trees that `debdiff`
unpacks for the review, stay in memory.

## Versions

`<Ubuntu version><mark>+gu7.<N>~<series version>`, for example
`6.6.4-1a+gu7.1~26.10` and `7.7.1+26.04.20260306-0ubuntu3+gu7.7~26.10`. `N`
increases when the patches change for the same Ubuntu version. A newer series
takes at least the `N` of an older one with the same Ubuntu version, and its
series version sorts higher (`+gu7.7~27.04` after `+gu7.7~26.10`). When an older
series gets a higher `N`, the newer one is built again with it, so that an
upgrade to the newer release replaces the packages of the older one.

dpkg sorts letters before `+`. Without the mark, a version built on an Ubuntu
update such as `6.6.4-1ubuntu0.1` would be lower than the one built on
`6.6.4-1`, and Launchpad would refuse it. The mark is `a` after a digit, `0`
after a letter (`26.10.2ubuntu0+gu7.1`), and nothing after an ubuntu or build
revision (`0ubuntu3`), whose updates add `.1`. Own packages, Firefox and
Thunderbird (built from Debian) and the sources of an older series have no
mark.

The changelog entry lists the patches with their hashes, the fingerprint of the
whole change, which decides whether a new version is needed, and the Ubuntu or
Debian version (`G-Unity7-Base`).

## Uploading and promoting

Nothing reaches users without the owner's approval:

1. `ppa.yml` (twice a day) builds the changed packages. A version with the
   same fingerprint as in the staging PPA (a new Ubuntu revision) is uploaded to
   `ppa:c4pp4/g-unity7-staging` right away, and so is the first version of a
   series with the fingerprint that another series has in staging (a new Ubuntu
   release). Any other version waits for review in the approval issue, which
   compares the first version of a series with the other series: `/upload` or
   `/reject`. An orig tarball that staging has in any series is not uploaded
   again. With the repository variable
   `STAGING_FROZEN` (any value, such as the reason), every version waits for
   review, for example while staging is tested before a promotion. Then
   `ppa.yml` checks that `g-unity7-desktop` installs from staging as intended.
2. `review.yml` (a few times a day) lists the staging versions that are newer
   than in `ppa:c4pp4/g-unity7`, with their build state. `/promote` copies them
   with their binaries, and `/promote --dry-run` only shows what it would copy.
   Packages of the same `GROUP` are promoted only together, the `desktop` group
   before the `mozilla` group, whose packages need it. A group is incomplete
   while a member waits for review, failed its last build, or is in neither
   PPA; `--force` promotes it anyway. `/retry` retries failed builds.
   `/upload` and `/promote` take only the versions that the issue showed before
   the command (for a command given with
   `gh workflow run review.yml -f command=<command>`, before its run was
   created), and `/upload <package>=<version>` only that version. After the
   uploads of `ppa.yml` or `/upload`, the issue is updated when staging lists
   the new versions, at most 5 minutes later. Launchpad lists an upload only
   after it has processed it, so a version that it lists later appears with the
   next update.
3. `g-unity7-apt-pin` keeps the PPA versions on users' systems until a newer
   version is promoted.

Each series in `SERIES` of `config.sh` has its own approval issue (with the
label `series:<series>`), and a command applies to the series of its issue.
`ppa.yml` runs the series one after the other, the oldest first, so that a
package with the same base in two series gets at least the same N in the newer
one. A series in `SERIES_CHECK_ONLY`, such as a new Ubuntu release before its
Feature Freeze, is only checked by `pr.yml`: its patches must apply and its
source packages must build, but nothing is uploaded and it has no approval
issue.

The approval issue also lists the packages whose build failed, those that
`ppa.yml` could not check (a Launchpad error stops only that package), those
that are behind Ubuntu or Debian for more than a day, the Mozilla releases that
Debian has not packaged after three days, and the overlay changes that the
ports may need, which `/ported` records as checked. Each changed file links to
its own diff in the comparison since the last check, because GitHub cannot
limit a comparison to some files; a renamed file, such as the ebuild of a
revision bump, shows both names. The overlay changes are in the issue of only
one series, the first that CI uploads from the overlay's master (`OVERLAY_REF`
empty), so that two issues do not show the same items. When another series
takes this place, such as when the overlay moves on to the next Ubuntu release
and the former series gets an `OVERLAY_REF`, its issue takes over the overlay
commits that `/ported` recorded. The issue of a new series starts from the
seeds of Ubuntu Unity that `g-unity7-desktop` was last compared with
(`SEEDS_CHECKED` in `approve.py`). A comment announces each new item, and an
overlay item again only when a commit changes its files. The checks for overlay
and archive changes and for packages behind run once a day, or at once with
`gh workflow run review.yml -f check=true`.

The last section of the issue shows how many times apt downloaded
`g-unity7-desktop` from the main PPA: each of its last three versions in all and
in the last seven days, without the successful jobs of `install.yml` that
install from the main PPA. Every system downloads each version of the
metapackage once, when it installs it or upgrades to it, so the count of the
newest version is about the number of systems that use it. Tests in a VM count
as well, and a failed job of `install.yml` is not subtracted, although it may
have downloaded the packages. The scheduled update reads the counts from
Launchpad once a day, or at once with `-f check=true`. The section does not keep
the issue open.

The issue keeps its state, such as the versions for review and the checked
items, in a comment at the top of its body: JSON compressed with gzip, in base64
lines (`base64 -d | gunzip` reads it). GitHub refuses an issue body of more than
65,536 characters. A longer issue shortens the long texts in its tables, and if
that is not enough, leaves out its last lines and says so. The state always
stays whole.

Only `/promote` puts versions into `ppa:c4pp4/g-unity7`, as copies from
staging. The signing key of the `launchpad` environment could upload there as
well, so every update of the approval issue checks that each version in the
main PPA was copied from staging. Any other version (an upload, or a copy from
another archive) is shown at the top of the issue and announced by a comment,
and the scheduled `review.yml` run fails until the version is deleted on
Launchpad.

If a broken version reaches the main PPA, fix it forward: Launchpad cannot
bring back an older version. Revert the change in the port or the overlay, let
`ppa.yml` build the next version, upload it with `/upload`, test it and promote
it. To stop the broken version from reaching more users meanwhile, delete it
from the main PPA on Launchpad; the systems that have it keep it until the
fixed version arrives.

`pr.yml` checks on every push that the patches of the changed packages still
apply, those of all packages when the scripts change, and every week.
`tests.yml` runs the tests when the scripts, the tests, `local/g-unity7-meta`
or `local/g-unity7-apt-pin` change, those of `g-unity7-cleanup` for each series
of `config.sh`, also for one that is only checked. `install.yml` installs Ubuntu
Unity, then `g-unity7-desktop` from each PPA, and runs `g-unity7-cleanup --yes`
in a container every week. Docker has no image of a new Ubuntu series at first,
so the test containers start from `ubuntu:26.10` and `tests/switch-series.sh`
switches them to the series they test. A PPA that has published nothing for a
series yet has nothing to check.

A local upload signs with the gpg-agent outside the container:

```sh
scripts/run-local.sh --gpg scripts/upload.sh libunity
```

## Launchpad setup

Both PPAs build for amd64 and i386 (Processors in the settings of the PPA).
Launchpad builds only the sources of its i386 list for i386; of the ports,
these are `gtk+3.0` and `ibus`. Steam and Wine install the i386 libraries of
GTK 3 and IBus, which must have the same version as the amd64 ones
(Multi-Arch: same), so without them G Unity⁷ does not install next to Steam or
Wine. `tests/staging/check.sh` checks it once the PPA has these builds.

## GitHub setup

- The `approve` label. Each series in `config.sh` has its own approval issue
  with this label and the label `series:<series>`, which `approve.py` creates.
  It locks the new issue, so that only collaborators and the bot can comment,
  and pins it above the issue list. If either fails, the run shows a warning,
  and `gh issue lock` or `gh issue pin` does it by hand. GitHub Mobile does not
  let even collaborators comment on a locked issue, so the owner unlocks it to
  comment there; the `lock` job of `review.yml` locks it again at once. The
  daily check closes and unpins the issue of a series that `config.sh` no
  longer uploads: nothing updates it any more, and a repository can pin only
  three issues.
- The `launchpad` environment for the uploads (`ppa.yml` and `/upload`), with
  deployment branches limited to `master`:
  - secrets `GPG_PRIVATE_KEY` (only the signing subkey:
    `gpg --armor --export-secret-subkeys <subkey>!`) and `GPG_PASSPHRASE`
  - variables `DEBEMAIL`, `DEBFULLNAME` and `GPG_KEY_ID`
- The `launchpad-api` environment for `/promote` and `/retry`, with deployment
  branches limited to `master`: secret `LP_CREDENTIALS` (a launchpadlib
  credentials file created by `scripts/lp_login.py`). With required reviewers,
  these commands also wait for a confirmation on GitHub.
- Repository variables `DEBEMAIL` and `DEBFULLNAME` for the build jobs, and
  `STAGING_FROZEN` while staging is frozen.
- Actions limited to those of GitHub, with SHA pinning required, and a ruleset
  for `master` that blocks force pushes and deletion.
