# Uploading and promoting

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
