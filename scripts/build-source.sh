#!/bin/bash
## Build the G Unity⁷ source package of a package for one series: the latest
##  Ubuntu source with the overlay patches, the ebuild's edits as one more patch
##  and the debian/ changes. Then check it and write a review.
##
## Usage: build-source.sh [--series <series>] [--force] <package>
##
##  --force  build even if the staging PPA has the same fingerprint
##
## Environment:
##  OVERLAY_DIR  gentoo-unity7 checkout (default: ../gentoo-unity7)
##  BUILD_DIR    output directory (default: build/)
##
## Output in BUILD_DIR/<series>/<package>/:
##  out/        the source package to be signed (.dsc, .changes, tarballs)
##  review/     debdiff.diff, code.diff, summary.md
##  result.env  STATUS (built|uptodate), PACKAGE, VERSION, FINGERPRINT, NEEDS_REVIEW, ...

set -euo pipefail
source "$(dirname "$0")"/lib.sh

series=${SERIES[0]}
force=
while [[ $# -gt 0 ]]; do
	case $1 in
		--series) series=$2; shift 2 ;;
		--force) force=1; shift ;;
		-h|--help) sed -n '2,/^$/s/^## \{0,1\}//p' "$0"; exit 0 ;;
		-*) die "Unknown option: $1" ;;
		*) break ;;
	esac
done
[[ $# -eq 1 ]] || die "Usage: $0 [--series <series>] [--force] <package>"
pkg=$1
series_version=${SERIES_VERSION[${series}]:-}
[[ -n ${series_version} ]] || die "Unknown series ${series}, see config.sh."
[[ -n ${DEBEMAIL} ]] || die "DEBEMAIL is not set."

OVERLAY_DIR=$(realpath "${OVERLAY_DIR:-${REPO_ROOT}/../gentoo-unity7}")
grep -Fqsx "gentoo-unity7" "${OVERLAY_DIR}"/profiles/repo_name \
	|| die "gentoo-unity7 overlay not found in ${OVERLAY_DIR}; set OVERLAY_DIR."

load_package "${pkg}" "${series}"

## For debian_edit and src_edit, as in the ebuild (FILESDIR is set once the
##  base version has picked the ehooks directory).
BRANDING_DIR="${REPO_ROOT}/branding"

export QUILT_PATCHES=debian/patches
export QUILT_PC=.pc
export QUILT_REFRESH_ARGS="-p ab --no-timestamps --no-index"
export QUILT_NO_DIFF_TIMESTAMPS=1
export DEBFULLNAME DEBEMAIL

base_dir="${BUILD_DIR:-${REPO_ROOT}/build}/${series}/${pkg}"
work="${base_dir}/work"
rm -rf "${base_dir}"
mkdir -p "${work}" "${base_dir}"/out "${base_dir}"/review

## The build uses the package directory, the scripts, config.sh and the
##  branding. A build with uncommitted changes in them or in the overlay files
##  it uses is marked dirty, and upload.sh refuses it.
repo_commit=$(git_commit "${REPO_ROOT}" "${PKG_DIR#"${REPO_ROOT}"/}" scripts config.sh branding)
[[ -n ${OVERLAY_REF[${series}]:-} ]] && einfo "Series ${series} is built from overlay ${OVERLAY_REF[${series}]}."
tree="${work}/tree"

## The unpacked trees (tree, check, orig-applied, and staging with the debian/
##  of the version in staging) are only needed while the package is built; a
##  Mozilla source has three of about 5 GB. They are removed when the script
##  succeeds and kept for inspection when it fails. The tarballs, out/ and
##  review/ stay.
remove_trees() {
	rm -rf "${tree}" "${work}"/check "${work}"/orig-applied "${work}"/staging
}

## Download source $1 version $2 with apt from the archive $3 (signed with
##  keyring $4) and its suites and components (the rest). The archive key signs
##  InRelease, which has the checksums of Sources, which has those of the .dsc
##  and its tarballs, so apt fails on any file that the archive did not publish.
apt_download() {
	local source=$1 version=$2 url=$3 keyring=$4 apt_dir="${work}/apt" suite try
	local -a apt_opts suites=( "${@:5}" )
	mkdir -p "${apt_dir}"/lists/partial "${apt_dir}"/cache/archives/partial
	for suite in "${suites[@]}"; do
		echo "deb-src [signed-by=${keyring}] ${url} ${suite}"
	done > "${apt_dir}"/sources.list
	apt_opts=(
		-o Dir::Etc::SourceList="${apt_dir}"/sources.list -o Dir::Etc::SourceParts=/dev/null
		-o Dir::State::Lists="${apt_dir}"/lists -o Dir::Cache="${apt_dir}"/cache
		-o Debug::NoLocking=true -o APT::Sandbox::User=root
	)
	## A mirror that is syncing serves indexes that do not match the Release
	##  file for minutes, and it may not have the version that the archive's
	##  API names yet
	for pause in 60 300 900 ""; do
		if apt-get "${apt_opts[@]}" -qq update >&2 \
			&& (cd "${work}" && apt-get "${apt_opts[@]}" -qq source --download-only "${source}=${version}" >&2); then
			break
		fi
		[[ -n ${pause} ]] || die "Download of ${source} ${version} from ${url} failed."
		ewarn "Download of ${source} ${version} from ${url} failed, trying again in $(( pause / 60 )) min."
		sleep "${pause}"
	done
	rm -rf "${apt_dir}"
	dsc_sha256=$(sha256sum "${work}/${source}_${version#*:}.dsc" | cut -d" " -f1)
}

## Check the files of a .dsc ($1) against its SHA256 checksums
dsc_check_files() {
	local dsc=$1
	(cd "$(dirname "${dsc}")" && awk '/^Checksums-Sha256:/ { take = 1; next } /^[^ ]/ { take = 0 }
		take && NF == 3 { print $1 "  " $3 }' "${dsc##*/}" | sha256sum --quiet -c -) \
		|| die "The files of ${dsc##*/} do not match its checksums."
}

## Check the signature of a Debian .dsc against the keys of the Debian
##  developers and keep its SHA256 and signer for the changelog.
debian_verify() {
	local dsc=$1 home status
	home=$(mktemp -d)
	status=$(gpg --homedir "${home}" --batch --no-default-keyring \
		--keyring /usr/share/keyrings/debian-keyring.gpg --status-fd 1 --verify "${dsc}" 2>/dev/null) || true
	rm -rf "${home}"
	## GnuPG reports VALIDSIG also for a key that is revoked (REVKEYSIG) or
	##  expired (EXPKEYSIG). An expired key is accepted: Debian developers
	##  extend their keys, and debian-keyring in Ubuntu may be older.
	! grep -q '^\[GNUPG:\] REVKEYSIG ' <<< "${status}" || die "${dsc##*/} is signed with a revoked key."
	dsc_signer=$(awk '$2 == "VALIDSIG" { print $3 }' <<< "${status}")
	[[ -n ${dsc_signer} ]] \
		|| die "${dsc##*/} has no valid signature of a Debian developer (or debian-keyring does not have the key yet)."
	einfo "${dsc##*/} is signed by ${dsc_signer} (Debian keyring)."
}

if [[ -n ${LOCAL:-} ]]; then
	## 1.-2. Own package: the source is local/<package> without package.sh, and
	##  its base version comes from its debian/changelog.
	mkdir -p "${tree}" "${work}"/debian.orig
	(cd "${PKG_DIR}" && tar --exclude=./package.sh --exclude=./series -cf - .) | (cd "${tree}" && tar -xf -)
	sed -i "s/@MAINTAINER@/${DEBFULLNAME} <${DEBEMAIL}>/" "${tree}"/debian/control "${tree}"/debian/changelog
	ubuntu_version=$(dpkg-parsechangelog -l "${tree}"/debian/changelog -S Version)
	orig_dsc=
	einfo "${SOURCE_NAME} ${ubuntu_version} (local/${pkg})"
else
	## 1. Latest Ubuntu version, the base version (ubuntu_version).
	## UBUNTU_SERIES: take a source that the series no longer has from an older one.
	## DEBIAN_SUITE: take the source from Debian (sid, experimental) instead.
	if [[ -n ${DEBIAN_SUITE:-} ]]; then
		read -r ubuntu_version debian_suite < <(python3 -I "${REPO_ROOT}"/scripts/lp.py \
			debian-version "${UBUNTU_SRC}" --suite "${DEBIAN_SUITE}")
		[[ -n ${ubuntu_version} ]] || die "${UBUNTU_SRC} is not in Debian ${DEBIAN_SUITE}."
		einfo "${UBUNTU_SRC} ${ubuntu_version} (Debian ${debian_suite})"
	else
		read -r ubuntu_version ubuntu_pocket < <(python3 -I "${REPO_ROOT}"/scripts/lp.py \
			ubuntu-version "${UBUNTU_SRC}" --series "${UBUNTU_SERIES:-${series}}")
		[[ -n ${ubuntu_version} && ${ubuntu_version} != None ]] \
			|| die "${UBUNTU_SRC} is not published in ${UBUNTU_SERIES:-${series}}."
		einfo "${UBUNTU_SRC} ${ubuntu_version} (${UBUNTU_SERIES:-${series}} ${ubuntu_pocket})"
	fi

	## 2. Download and unpack without patches.
	if [[ -n ${DEBIAN_SUITE:-} ]]; then
		debian_suites=()
		for suite in ${DEBIAN_SUITE}; do
			debian_suites+=( "${suite} main" )
		done
		apt_download "${UBUNTU_SRC}" "${ubuntu_version}" https://deb.debian.org/debian \
			/usr/share/keyrings/debian-archive-keyring.gpg "${debian_suites[@]}"
	elif [[ -n ${UBUNTU_SERIES:-} ]]; then
		## Older series are signed only with the 2012 archive keys, whose
		##  bindings use SHA-1, which apt rejects since 2026. Their sources do not
		##  change, so take them from Launchpad over HTTPS and check the .dsc
		##  against DSC_SHA256 in package.sh, and its files against the .dsc.
		ubuntu_suite="${UBUNTU_SERIES} (Launchpad)"
		[[ -n ${DSC_SHA256:-} ]] || die "UBUNTU_SERIES needs DSC_SHA256 (the SHA256 of the .dsc) in package.sh."
		(cd "${work}" && pull-lp-source --download-only "${UBUNTU_SRC}" "${ubuntu_version}" >&2) \
			|| die "Download of ${UBUNTU_SRC} ${ubuntu_version} failed."
		dsc_sha256=$(sha256sum "${work}/${UBUNTU_SRC}_${ubuntu_version#*:}.dsc" | cut -d" " -f1)
		[[ ${dsc_sha256} == "${DSC_SHA256}" ]] \
			|| die "${UBUNTU_SRC}_${ubuntu_version#*:}.dsc has the SHA256 ${dsc_sha256}, not DSC_SHA256 ${DSC_SHA256}."
		dsc_check_files "${work}/${UBUNTU_SRC}_${ubuntu_version#*:}.dsc"
	else
		ubuntu_suite=${series}
		case ${ubuntu_pocket} in
			Updates) ubuntu_suite+=-updates ;;
			Security) ubuntu_suite+=-security ;;
		esac
		apt_download "${UBUNTU_SRC}" "${ubuntu_version}" http://archive.ubuntu.com/ubuntu \
			/usr/share/keyrings/ubuntu-archive-keyring.gpg "${ubuntu_suite} main restricted universe multiverse"
	fi
	orig_dsc="${work}/${UBUNTU_SRC}_${ubuntu_version#*:}.dsc"
	[[ -n ${DEBIAN_SUITE:-} ]] && debian_verify "${orig_dsc}"
	dpkg-source --no-check -x --skip-patches "${orig_dsc}" "${tree}" >/dev/null \
		|| die "Unpacking ${orig_dsc##*/} failed."
	cp -a "${tree}"/debian "${work}"/debian.orig

	## Derived source package (SOURCE_NAME): the Ubuntu source under another
	##  name, with its orig tarball copied under that name.
	if [[ ${SOURCE_NAME} != "${UBUNTU_SRC}" ]]; then
		upstream=${ubuntu_version#*:}
		upstream=${upstream%-*}
		sed -i "s/^Source: .*/Source: ${SOURCE_NAME}/" "${tree}"/debian/control
		grep -qx "Source: ${SOURCE_NAME}" "${tree}"/debian/control || die "Renaming the source failed."
		for f in "${work}/${UBUNTU_SRC}_${upstream}".orig*.tar.*; do
			[[ -f ${f} ]] && cp "${f}" "${work}/${SOURCE_NAME}_${f#"${work}/${UBUNTU_SRC}_"}"
		done
		einfo "Derived source ${SOURCE_NAME} from ${UBUNTU_SRC}."
	fi
fi

format=$(cat "${tree}"/debian/source/format 2>/dev/null || echo "1.0")
if [[ -z ${PATCH_MODE:-} ]]; then
	case ${format} in
		"3.0 (quilt)") PATCH_MODE=quilt ;;
		"1.0")
			PATCH_MODE=direct
			if has_patches "${tree}"; then
				grep -q quilt "${tree}"/debian/rules "${tree}"/debian/control \
					|| die "Format 1.0 with a debian/patches/series that quilt does not apply; set PATCH_MODE."
				PATCH_MODE=quilt
			fi
			;;
		*) PATCH_MODE=direct ;;
	esac
fi
einfo "Source format ${format}, patch mode ${PATCH_MODE}."

## The ehooks directory for this base version, as the overlay picks it
##  (firefox-160:rapid for Firefox 160, firefox:rapid otherwise).
resolve_overlay_pkg "${OVERLAY_DIR}" "${ubuntu_version}"
[[ ${OVERLAY_PKG:-} != "${OVERLAY_PKG_DECLARED:-${OVERLAY_PKG:-}}" ]] \
	&& einfo "Overlay ${OVERLAY_PKG} for ${ubuntu_version} (instead of ${OVERLAY_PKG_DECLARED})."
FILESDIR="${OVERLAY_DIR}/${OVERLAY_PKG:-}/files"
overlay_paths=( ${OVERLAY_PKG:+"${OVERLAY_PKG}"} "${OVERLAY_FILES[@]}" )
[[ -n ${OVERLAY_PKG_DECLARED:-} && ${OVERLAY_PKG_DECLARED} != "${OVERLAY_PKG:-}" ]] \
	&& overlay_paths+=( "${OVERLAY_PKG_DECLARED}" )
overlay_commit=$(git_commit "${OVERLAY_DIR}" "${overlay_paths[@]}")
[[ ${overlay_commit} == *-dirty ]] && ewarn "The overlay files of ${pkg} have uncommitted changes."
[[ ${repo_commit} == *-dirty ]] && ewarn "${pkg}, the scripts or the branding have uncommitted changes."

cd "${tree}"

## 3. debian/ changes, made before the Ubuntu patches are applied, because they
##  may change them (debian/patches/series). A file of the port replaces a
##  file of the Ubuntu source only if package.sh lists it in DEBIAN_REPLACES,
##  so that a file that Ubuntu adds later is not lost unnoticed.
if [[ -z ${LOCAL:-} && -d ${PKG_DIR}/debian ]]; then
	while IFS= read -r -d '' file; do
		file=${file#"${PKG_DIR}"/}
		[[ -e ${file} && " ${DEBIAN_REPLACES[*]:-} " != *" ${file} "* ]] || continue
		die "packages/${pkg}/${file} would replace ${file} of the Ubuntu source. Check it and add it to DEBIAN_REPLACES in package.sh."
	done < <(find "${PKG_DIR}"/debian -type f -print0)
	cp -a "${PKG_DIR}"/debian/. debian/
fi
if declare -F local_prepare >/dev/null; then
	local_prepare || die "local_prepare failed."
fi
if declare -F debian_edit >/dev/null; then
	debian_edit || die "debian_edit failed."
fi
## The relations with a G Unity⁷ version take the bases of this series
##  (RELATION_BASES in series/<series>.sh).
if [[ ${#RELATION_BASES[@]} -gt 0 ]]; then
	relation_bases debian/control* || die "RELATION_BASES of series/${series}.sh does not match debian/control."
fi

## Apply the Ubuntu patches first; the overlay patches go on top of them.
if [[ ${PATCH_MODE} == quilt ]] && has_patches .; then
	quilt push -a -q --fuzz=0 >/dev/null || die "The Ubuntu patches do not apply."
fi

## Patch lines for the changelog ("name hash"). The fingerprint is made from them.
patch_lines=()
patch_names=()
dep3_dir="${work}/patches"
mkdir -p "${dep3_dir}"

## Apply a DEP-3 patch ($1) named $2.
add_patch() {
	local file=$1 name=$2
	if [[ ${PATCH_MODE} == quilt ]]; then
		quilt import -P "g-unity7/${name}" "${file}" >/dev/null || die "quilt import of ${name} failed."
		quilt push -q --fuzz=0 >/dev/null || die "${name} does not apply (see quilt push --fuzz=0)."
	else
		patch -p1 -s --fuzz=0 --no-backup-if-mismatch -i "${file}" || die "${name} does not apply."
	fi
}

## 4. Overlay patches, or the port's files that replace them (port_patch).
for name in "${PATCHES[@]}"; do
	port=$(port_patch "${name}")
	if [[ -n ${port} ]]; then
		src="${REPO_ROOT}/${port}"
		origin="${G_UNITY7_URL}/blob/${repo_commit%-dirty}/${port}"
	else
		src="${OVERLAY_DIR}/${OVERLAY_PKG}/files/${name}"
		origin="${OVERLAY_URL}/blob/${overlay_commit%-dirty}/${OVERLAY_PKG}/files/${name}"
	fi
	[[ -f ${src} ]] || die "Patch ${name} not found (${src})."
	python3 -I "${REPO_ROOT}"/scripts/dep3.py "${src}" --name "${name}" --origin "${origin}" \
		--author "${DEBFULLNAME}" --email "${DEBEMAIL}" > "${dep3_dir}/${name}"
	add_patch "${dep3_dir}/${name}" "${name}"
	patch_lines+=( "${name} $(short_hash < "${src}")" )
	patch_names+=( "${name}" )
	einfo "Applied ${name}"
done

## 5. The ebuild's edits (src_edit) as one more patch.
if declare -F src_edit >/dev/null; then
	git_tree=( git -c safe.directory='*' -c core.excludesFile=/dev/null -c core.attributesFile=/dev/null
		-c user.name=g-unity7 -c user.email=g-unity7@localhost -c maintenance.auto=false -c gc.auto=0 )
	"${git_tree[@]}" init -q
	"${git_tree[@]}" add -A -f .
	"${git_tree[@]}" commit -q -m snapshot
	src_edit || die "src_edit failed."
	"${git_tree[@]}" add -A -f .
	edits="${work}/ebuild-edits.diff"
	"${git_tree[@]}" diff --cached --no-color --no-renames -p > "${edits}"
	if [[ ! -s ${edits} ]]; then
		die "src_edit changed nothing."
	fi
	if [[ ${PATCH_MODE} == quilt ]]; then
		"${git_tree[@]}" diff --cached --numstat | grep -q '^-' \
			&& die "src_edit changed a binary file, which quilt can't patch."
		"${git_tree[@]}" reset -q --hard
	fi
	rm -rf .git
	{
		echo "Description: Edits from the gentoo-unity7 ebuild"
		echo " Changes that the ${OVERLAY_PKG} ebuild makes with sed and other"
		echo " commands in src_prepare, ported in packages/${pkg}/package.sh."
		echo "Author: ${DEBFULLNAME} <${DEBEMAIL}>"
		echo "Origin: vendor, ${G_UNITY7_URL}/blob/${repo_commit%-dirty}/packages/${pkg}/package.sh"
		echo "Forwarded: not-needed"
		echo "---"
		cat "${edits}"
	} > "${dep3_dir}"/ebuild-edits.patch
	[[ ${PATCH_MODE} == quilt ]] && add_patch "${dep3_dir}"/ebuild-edits.patch ebuild-edits.patch
	patch_lines+=( "ebuild-edits.patch $(changed_lines < "${edits}" | short_hash)" )
	patch_names+=( ebuild-edits.patch )
	einfo "Applied ebuild-edits.patch"
fi

## 6. Leave the patches unapplied; dpkg-source and debian/rules apply them.
if [[ ${PATCH_MODE} == quilt ]]; then
	quilt pop -a -q >/dev/null 2>&1 || true
	rm -rf .pc
fi

## Hash of the debian/ changes, without the changelog, the overlay patches and
##  their lines in the series file, which have their own patch lines. Ubuntu
##  patches and series lines changed by debian_edit count, such as zeitgeist's
##  pre_populator.patch or nux's Debian PCRE2 patch.
debian_diff="${work}/debian.diff"
debian_changes "${work}" -Nura > "${debian_diff}"
## The same changes for the review, before dpkg-buildpackage adds debian/files,
##  with a binary file as one line
debian_changes "${work}" -Nur > "${work}"/debian-review.diff
if [[ -n ${LOCAL:-} ]]; then
	## The whole source of an own package.
	patch_lines+=( "source $(find . -type f ! -path ./debian/changelog -print0 | LC_ALL=C sort -z \
		| xargs -0 sha256sum | short_hash)" )
elif [[ -n $(changed_lines < "${debian_diff}") ]]; then
	## Only changed lines count, because a series file with only the overlay
	##  patches added still leaves its header in the diff
	patch_lines+=( "debian $(changed_lines < "${debian_diff}" | short_hash)" )
fi
[[ ${#patch_lines[@]} -gt 0 ]] || die "Nothing changes in ${pkg}."

input=$(input_hash "${OVERLAY_DIR}")
fingerprint=$( { echo "format ${FORMAT_VERSION}"; printf '%s\n' "${patch_lines[@]}"; } | sha256sum | cut -c1-32)

## 8. Version: <ubuntu version><mark>+gu7.<N>~<series version>.
staging_json=$(python3 -I "${REPO_ROOT}"/scripts/lp.py ppa-latest "${SOURCE_NAME}" \
	--ppa "${PPA_STAGING}" --series "${series}")
main_json=$(python3 -I "${REPO_ROOT}"/scripts/lp.py ppa-latest "${SOURCE_NAME}" \
	--ppa "${PPA_MAIN}" --series "${series}")
json_get() {
	python3 -I -c 'import json,sys; d=json.loads(sys.argv[1]); print(d.get(sys.argv[2], ""))' "$1" "$2"
}
staging_version=$(json_get "${staging_json}" version)
staging_fingerprint=$(json_get "${staging_json}" fingerprint)

## The mark between the Ubuntu version and +gu7 (see version_mark). Own
##  packages, the Debian sources of Firefox and Thunderbird, whose next versions
##  are higher anyway, and the sources of an older series, which do not change,
##  have none.
mark=
[[ -n ${LOCAL:-} || -n ${DEBIAN_SUITE:-} || -n ${UBUNTU_SERIES:-} ]] || mark=$(version_mark "${ubuntu_version}")
marked=${ubuntu_version}${mark}
suffix_re="^(.*)\+${VERSION_TAG}\.([0-9]+)~[0-9.]+$"
## A newer series takes at least the N of an older one with the same base, as
##  its series version sorts higher (+gu7.7~27.04 after +gu7.7~26.10): an
##  upgrade to it then replaces the package of the older series. When an older
##  series gets a higher N, the newer one is built again with that N, also if
##  nothing changed in it (plan.sh).
## The newest staging versions of the other series also tell whether the first
##  version of a series needs review (below) and whether staging has the orig
##  tarballs (step 9).
declare -A other_version=() other_fingerprint=()
for other in "${SERIES[@]}"; do
	[[ ${other} != "${series}" ]] || continue
	other_json=$(python3 -I "${REPO_ROOT}"/scripts/lp.py ppa-latest "${SOURCE_NAME}" \
		--ppa "${PPA_STAGING}" --series "${other}")
	other_version[${other}]=$(json_get "${other_json}" version)
	other_fingerprint[${other}]=$(json_get "${other_json}" fingerprint)
done
older_n=0
for older in "${SERIES[@]}"; do
	[[ ${older} != "${series}" ]] || break
	older_version=${other_version[${older}]}
	[[ ${older_version} =~ ${suffix_re} && ${BASH_REMATCH[1]} == "${marked}" ]] || continue
	if [[ ${BASH_REMATCH[2]} -gt ${older_n} ]]; then
		older_n=${BASH_REMATCH[2]}
		einfo "${SOURCE_NAME} ${older_version} in ${older}: N is at least ${older_n}."
	fi
done
n=1
needs_review=1
if [[ ${staging_version} =~ ${suffix_re} ]]; then
	staging_base=${BASH_REMATCH[1]}
	staging_n=${BASH_REMATCH[2]}
	[[ ${staging_fingerprint} == "${fingerprint}" ]] && needs_review=
	if [[ ${staging_base} == "${marked}" ]]; then
		if [[ -z ${needs_review} && -z ${force} && ${staging_n} -ge ${older_n} ]]; then
			einfo "${SOURCE_NAME} ${staging_version} in ${PPA_STAGING} is up to date."
			cat > "${base_dir}"/result.env <<-EOF
				STATUS=uptodate
				PACKAGE=${pkg}
				SOURCE=${SOURCE_NAME}
				VERSION=${staging_version}
				BASE=${ubuntu_version}
				FINGERPRINT=${fingerprint}
				INPUT=${input}
			EOF
			remove_trees
			exit 0
		fi
		n=$(( staging_n + 1 ))
	fi
elif [[ -z ${staging_version} ]]; then
	## The first version of a series, such as of a new Ubuntu release, needs no
	##  review when another series has its fingerprint in staging: the same
	##  patches on another base, as after a new Ubuntu revision
	for other in "${!other_fingerprint[@]}"; do
		[[ -n ${other_fingerprint[${other}]} && ${other_fingerprint[${other}]} == "${fingerprint}" ]] || continue
		needs_review=
		einfo "${SOURCE_NAME} ${other_version[${other}]} in ${other} has the same fingerprint: no review needed."
		break
	done
fi
## Launchpad refuses a version that the staging PPA had, also a deleted one,
##  which ppa-latest does not show. The series version makes the versions of
##  two series differ, so only this series counts.
used_n=$(python3 -I "${REPO_ROOT}"/scripts/lp.py ppa-max-n "${SOURCE_NAME}" --ppa "${PPA_STAGING}" \
	--base "${marked}" --tag "${VERSION_TAG}" --series-version "${series_version}")
[[ ${used_n} -lt ${n} ]] || n=$(( used_n + 1 ))
[[ ${n} -ge ${older_n} ]] || n=${older_n}
version="${marked}+${VERSION_TAG}.${n}~${series_version}"

## "Changes since" compares with the version that users have from the main PPA.
changes_since=()
main_version=$(json_get "${main_json}" version)
if [[ -n ${main_version} ]]; then
	mapfile -t changes_since < <(python3 -I - "${main_json}" "${patch_lines[@]}" <<-'EOF'
		import json, sys
		old = json.loads(sys.argv[1]).get("patches", {})
		new = dict(line.split(" ", 1) for line in sys.argv[2:])
		for name in new:
		    if name not in old:
		        print(f"added: {name}")
		    elif old[name] != new[name]:
		        print(f"updated: {name}")
		for name in old:
		    if name not in new:
		        print(f"removed: {name}")
	EOF
	)
	if [[ ${#changes_since[@]} -eq 0 ]]; then
		if [[ ${main_version} =~ ${suffix_re} && ${BASH_REMATCH[1]} != "${marked}" ]]; then
			changes_since=( "rebased on ${ubuntu_version}" )
		else
			changes_since=( "No-change rebuild" )
		fi
	fi
fi

entry="${work}/changelog.entry"
{
	echo "${SOURCE_NAME} (${version}) ${series}; urgency=medium"
	echo
	if [[ -n ${OVERLAY_PKG:-} ]]; then
		echo "  * G Unity⁷ patches from c4pp4/gentoo-unity7@$(short_commit "${overlay_commit}"),"
		echo "    built from c4pp4/g-unity7@$(short_commit "${repo_commit}")."
	else
		echo "  * G Unity⁷ package from c4pp4/g-unity7@$(short_commit "${repo_commit}")."
	fi
	## A Debian source: show where it comes from and that only our changes were
	##  added. Launchpad cannot diff Firefox and Thunderbird.
	if [[ -n ${DEBIAN_SUITE:-} ]]; then
		echo "  * Based on ${ubuntu_version} from Debian ${debian_suite}, with only the"
		echo "    G Unity⁷ patches below and the debian/ changes from"
		echo "    packages/${pkg}/package.sh."
		echo "  * ${orig_dsc##*/} signed by"
		echo "    ${dsc_signer},"
		echo "    SHA256 ${dsc_sha256}."
	elif [[ -z ${LOCAL:-} ]]; then
		echo "  * Based on ${ubuntu_version} from Ubuntu ${ubuntu_suite}:"
		echo "    ${orig_dsc##*/}"
		echo "    SHA256 ${dsc_sha256}."
	fi
	if [[ ${#changes_since[@]} -gt 0 ]]; then
		echo "  * Changes since ${main_version} (ppa:${PPA_MAIN}):"
		printf '    - %s\n' "${changes_since[@]}"
	fi
	echo "  * Patches:"
	for line in "${patch_lines[@]}"; do
		echo "    - ${line% *} [${line##* }]"
	done
	echo "  * G-Unity7-Fingerprint: ${fingerprint}"
	echo "  * G-Unity7-Input: ${input}"
	echo "  * G-Unity7-Base: ${ubuntu_version}"
	echo
	echo " -- ${DEBFULLNAME} <${DEBEMAIL}>  $(date -R)"
	echo
} > "${entry}"
cat "${entry}" debian/changelog > "${work}"/changelog.new
mv "${work}"/changelog.new debian/changelog
dpkg-parsechangelog -S Version >/dev/null || die "The generated changelog is not valid."
einfo "Version ${version}"

## 9. Source package. The orig tarballs are left out of the upload if the
##  staging PPA already has a version with the same upstream version, in any
##  series: Launchpad looks for them in the whole archive. Those of Firefox and
##  Thunderbird have more than 800 MB.
orig_opt=-sa
upstream_of() { local v=${1#*:}; echo "${v%-*}"; }
upstream=$(upstream_of "${version}")
if compgen -G "${work}/${SOURCE_NAME}_${upstream}.orig*" >/dev/null; then
	for v in "${staging_version}" "${other_version[@]}"; do
		[[ -n ${v} && $(upstream_of "${v}") == "${upstream}" ]] || continue
		orig_opt=-sd
		einfo "The orig tarball of ${upstream} is already in ${PPA_STAGING} and is not uploaded again."
		break
	done
fi
dpkg-buildpackage -S "${orig_opt}" -d -nc -us -uc >"${work}"/dpkg-buildpackage.log 2>&1 \
	|| { tail -n 30 "${work}"/dpkg-buildpackage.log >&2; die "dpkg-buildpackage failed."; }
changes="${work}/${SOURCE_NAME}_${version#*:}_source.changes"
dsc="${work}/${SOURCE_NAME}_${version#*:}.dsc"
dcmd cp "${changes}" "${base_dir}"/out/
cp "${work}"/dpkg-buildpackage.log "${base_dir}"/out/

## 10. Check that every patch applies without fuzz to the unpacked package.
check="${work}/check"
dpkg-source --no-check -x --skip-patches "${dsc}" "${check}" >/dev/null || die "Unpacking ${dsc##*/} failed."
## A source without patches, such as zim with only debian/ changes, has no
##  series file, on which quilt fails.
if [[ ${PATCH_MODE} == quilt ]] && has_patches "${check}"; then
	(cd "${check}" && quilt push -a -q --fuzz=0 >/dev/null) || die "The patches of ${dsc##*/} do not apply without fuzz."
fi
einfo "Patches apply without fuzz."

## 11. Review. A version for review is also compared with the one in staging.
staging_args=()
[[ -n ${needs_review} ]] && staging_args=( --staging "${staging_version}" --staging-ppa "${PPA_STAGING}" )
"${REPO_ROOT}"/scripts/make-review.sh \
	--orig "${orig_dsc}" --new "${dsc}" --checked "${check}" --work "${work}" \
	--entry "${entry}" --mode "${PATCH_MODE}" --out "${base_dir}"/review \
	--package "${pkg}" --series "${series}" --overlay-pkg "${OVERLAY_PKG:-}" --overlay-commit "${overlay_commit}" \
	"${staging_args[@]}" -- "${patch_names[@]}"

printf '%s\n' "${patch_lines[@]}" > "${base_dir}"/patches.txt
dirty=
[[ ${repo_commit}${overlay_commit} == *-dirty* ]] && dirty=1
cat > "${base_dir}"/result.env <<-EOF
	STATUS=built
	PACKAGE=${pkg}
	SOURCE=${SOURCE_NAME}
	VERSION=${version}
	BASE=${ubuntu_version}
	FINGERPRINT=${fingerprint}
	INPUT=${input}
	NEEDS_REVIEW=${needs_review}
	GROUP=${GROUP:-}
	CHANGES=out/${changes##*/}
	STAGING_VERSION=${staging_version}
	MAIN_VERSION=${main_version}
	DIRTY=${dirty}
EOF
remove_trees
einfo "Done: ${base_dir}/out/${changes##*/}$([[ -n ${needs_review} ]] && echo ", review needed")"
