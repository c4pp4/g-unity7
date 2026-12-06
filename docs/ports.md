# Ports

Each package is the latest Ubuntu source with:

- the patches that the overlay ebuild applies (from the overlay's `files/`
  directory),
- the edits that the ebuild makes with `sed` and other commands, as one more
  patch,
- the `debian/` changes that the port needs.

Changes that only matter on Gentoo (libdir, OpenRC, the Portage sandbox, …) are
left out. The patches are taken from the overlay at build time, so a patch
changed in the overlay is included in the next package version automatically.

## `packages/<package>/package.sh`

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
