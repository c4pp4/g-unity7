# Setup

## Launchpad

Both PPAs build for amd64 and i386 (Processors in the settings of the PPA).
Launchpad builds only the sources of its i386 list for i386; of the ports,
these are `gtk+3.0` and `ibus`. Steam and Wine install the i386 libraries of
GTK 3 and IBus, which must have the same version as the amd64 ones
(Multi-Arch: same), so without them G Unity⁷ does not install next to Steam or
Wine. `tests/staging/check.sh` checks it once the PPA has these builds.

## GitHub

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
