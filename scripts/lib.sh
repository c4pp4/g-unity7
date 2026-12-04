# shellcheck shell=bash
# Common functions for the G Unity⁷ scripts.

REPO_ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)

color_green=$(tput bold 2>/dev/null; tput setaf 2 2>/dev/null) || true
color_yellow=$(tput bold 2>/dev/null; tput setaf 3 2>/dev/null) || true
color_red=$(tput bold 2>/dev/null; tput setaf 1 2>/dev/null) || true
color_norm=$(tput sgr0 2>/dev/null) || true

einfo() {
	echo " ${color_green}*${color_norm} $*" >&2
}

ewarn() {
	echo " ${color_yellow}*${color_norm} $*" >&2
}

die() {
	echo " ${color_red}*${color_norm} $*" >&2
	exit 1
}

source "${REPO_ROOT}"/config.sh

## Print the first 12 hex digits of the SHA-256 hash of stdin.
short_hash() {
	sha256sum | cut -c1-12
}

## Succeed if the source tree $1 has a patch in debian/patches/series. A series
##  file with only an empty line or comments has none, and quilt fails on it.
has_patches() {
	grep -q '^[^#[:space:]]' "$1"/debian/patches/series 2>/dev/null
}

## For src_edit: merge the po files from tarball $1 (po/*.po) into the po files
##  of the source in the current directory, like "msgcat --use-first" in the
##  ehooks, but only append the messages that the source lacks, so that the
##  files are not reformatted.
merge_translations() {
	local tmp po target body
	tmp=$(mktemp -d) || return 1
	tar -xf "$1" -C "${tmp}" || return 1
	for po in "${tmp}"/po/*.po; do
		target=po/${po##*/}
		[[ -f ${target} ]] || continue
		rm -f "${tmp}"/unique.po "${tmp}"/add.po
		msgattrib --no-obsolete -o "${tmp}"/new.po "${po}" || return 1
		# Every message in the source counts as defined, including fuzzy and #
		#  untranslated ones, which msgcat ignores, and obsolete ones, because #
		#  msgfmt from gettext 1.0 rejects an active duplicate of them #
		msgattrib --clear-obsolete --clear-fuzzy -o "${tmp}"/all.po "${target}" || return 1
		msgen -o "${tmp}"/old.po "${tmp}"/all.po || return 1
		# Messages defined only once, and of those, the ones from the tarball #
		msgcat --less-than=2 -o "${tmp}"/unique.po "${tmp}"/new.po "${tmp}"/old.po || return 1
		[[ -f ${tmp}/unique.po ]] || continue
		msgcomm --more-than=1 -o "${tmp}"/add.po "${tmp}"/unique.po "${tmp}"/new.po || return 1
		[[ -f ${tmp}/add.po ]] || continue
		# Without the header entry #
		body=$(awk 'BEGIN { RS = ""; ORS = "\n\n" } NR > 1' "${tmp}"/add.po)
		[[ -z ${body} ]] || printf '\n%s\n' "${body}" >> "${target}"
	done
	rm -rf "${tmp}"
}

## Print what goes between the Ubuntu version $1 that a port is built on and
##  +gu7, so that the versions built on the next Ubuntu updates of it compare
##  higher. dpkg sorts letters before "+", so 6.6.4-1ubuntu0.1+gu7.1, built on
##  the update 6.6.4-1ubuntu0.1, would be lower than 6.6.4-1+gu7.3:
##   - "a" after a digit: 6.6.4-1a+gu7.1 < 6.6.4-1ubuntu0.1, 6.6.4-1build1 and
##     6.6.4-1.1 (letters sort before "." too), but > 6.6.4-1;
##   - nothing after an ubuntu or build revision, whose updates add ".1":
##     0ubuntu3+gu7.7 < 0ubuntu3.1+gu7.1;
##   - "0" after a letter, such as 26.10.2ubuntu, where +gu7 would join the
##     letters and the update 26.10.2ubuntu0.1 would compare lower.
version_mark() {
	if [[ $1 =~ [[:alpha:]]$ ]]; then
		echo 0
	elif [[ $1 =~ (ubuntu|build)[0-9]+(\.[0-9]+)*$ ]]; then
		echo
	else
		echo a
	fi
}

## Make the prerm of binary package $1 remove the files $2... when another
##  version without +gu7 replaces the package, such as the Ubuntu one after
##  ppa-purge: dpkg keeps the conffiles that the new version does not have. For
##  debian_edit.
prerm_remove_on_downgrade() {
	local package=$1 file=debian/$1.prerm snippet
	shift
	[[ -f ${file} || ! -f debian/prerm ]] || file=debian/prerm
	snippet=$(printf '%s\n' \
		'## Remove the files of G Unity⁷ that the version that replaces this one,' \
		'##  such as the Ubuntu one after ppa-purge, does not have (dpkg keeps them)' \
		'if [ "$1" = upgrade ] && ! echo "$2" | grep -q "+gu7"; then' \
		"	rm -f $*" \
		'fi')
	if [[ -f ${file} ]]; then
		grep -qx '#DEBHELPER#' "${file}" || return 1
		SNIPPET=${snippet} awk '$0 == "#DEBHELPER#" { print ENVIRON["SNIPPET"]; print "" } { print }' \
			"${file}" > "${file}.new" || return 1
		mv "${file}.new" "${file}" || return 1
	else
		printf '#!/bin/sh\nset -e\n\n%s\n\n#DEBHELPER#\n' "${snippet}" > "${file}" || return 1
	fi
	grep -qF 'grep -q "+gu7"' "${file}"
}

## Append make target $1 with the recipe lines $2... (each after a tab) to
##  debian/rules, after an empty line; --comment <text> first adds a comment
##  line before the target. Fail if debian/rules has the target already: make
##  would replace that recipe with this one without a word.
rules_add_target() {
	local comment= target
	if [[ $1 == --comment ]]; then
		comment=$2
		shift 2
	fi
	target=$1
	shift
	! grep -Eq "^${target}[[:space:]]*:" debian/rules || return 1
	{
		echo
		[[ -z ${comment} ]] || echo "# ${comment}"
		echo "${target}:"
		printf '\t%s\n' "$@"
	} >> debian/rules || return 1
	grep -Fqx "${target}:" debian/rules
}

## Print only the added and removed lines of a diff on stdin, so that the
##  hash of a change does not depend on its context. A "--- " line is a file
##  header only when a "+++ " line follows it; otherwise it is a removed line
##  that starts with "-- ", and a "+++ " line without it an added line that
##  starts with "++ ".
changed_lines() {
	LC_ALL=C awk '
		function flush() { if (held != "") print held; held = "" }
		/^\+\+\+ / { if (held != "") { held = ""; next } print; next }
		{ flush() }
		/^--- / { held = $0; next }
		/^[+-]/ { print }
		END { flush() }
	'
}

## Print the debian/ changes of a port in the work directory $1 (tree/debian
##  against the Ubuntu debian.orig), without the changelog, the overlay patches
##  in debian/patches/g-unity7/ and their lines in the series file, which have
##  their own patch lines. $2 holds the options of diff: -Nura for the hash,
##  with binary files as text, and -Nur for the review, which shows a binary
##  file as one line.
debian_changes() {
	(cd "$1" && diff "$2" -x changelog debian.orig tree/debian || true) \
		| awk '/^diff / { skip = ($NF ~ /\/debian\/patches\/g-unity7\//); series = ($NF ~ /\/debian\/patches\/series$/) }
			/^Binary files / { skip = ($0 ~ /\/debian\/patches\/g-unity7\//) }
			!skip && !(series && /^\+g-unity7\//)'
}

## Print the size of file $1 in bytes, or ? if it cannot be read.
file_size() {
	stat -c %s "$1" 2>/dev/null || echo "?"
}

## Print the debian/ changes of debian_changes -Nur on stdin with each binary
##  file of the work directory $1 as a line with its size (while the tree and
##  debian.orig are there).
debian_binary_lines() {
	local work=$1 line old new
	while IFS= read -r line; do
		if [[ ${line} =~ ^Binary\ files\ debian\.orig/(.+)\ and\ tree/debian/(.+)\ differ$ ]]; then
			old="${work}/debian.orig/${BASH_REMATCH[1]}"
			new="${work}/tree/debian/${BASH_REMATCH[2]}"
			if [[ ! -e ${old} ]]; then
				line="Binary file debian/${BASH_REMATCH[2]}: added, $(file_size "${new}") bytes"
			elif [[ ! -e ${new} ]]; then
				line="Binary file debian/${BASH_REMATCH[1]}: removed, $(file_size "${old}") bytes"
			else
				line="Binary file debian/${BASH_REMATCH[2]}: $(file_size "${old}") → $(file_size "${new}") bytes"
			fi
		fi
		printf '%s\n' "${line}"
	done
}

## Print the files and symlinks of directory $1, without changelog files, as
##  paths relative to it in C order.
debian_files() {
	(cd "$1" && find . \( -type f -o -type l \) ! -name changelog -printf '%P\n' | LC_ALL=C sort)
}

## Print the files of debian/ directory $2 that differ from those of directory
##  $1, without changelog files, as Markdown list items: added, changed or
##  removed, with the target of a symlink and the size of a binary file.
debian_since() {
	local old=$1 new=$2 line path what file note
	LC_ALL=C comm <(debian_files "${old}") <(debian_files "${new}") | while IFS= read -r line; do
		case ${line} in
			$'\t\t'*)
				path=${line#$'\t\t'}
				if [[ -L ${old}/${path} || -L ${new}/${path} ]]; then
					[[ $(readlink "${old}/${path}") != "$(readlink "${new}/${path}")" ]] || continue
				else
					! cmp -s "${old}/${path}" "${new}/${path}" || continue
				fi
				what=changed file=${new}/${path} ;;
			$'\t'*) path=${line#$'\t'} what=added file=${new}/${path} ;;
			*) path=${line} what=removed file=${old}/${path} ;;
		esac
		note=
		if [[ -L ${file} ]]; then
			note=" (symlink to \`$(readlink "${file}")\`)"
		elif [[ -s ${file} ]] && ! grep -qI '' "${file}"; then
			if [[ ${what} == changed && ! -L ${old}/${path} ]]; then
				note=" (binary, $(file_size "${old}/${path}") → $(file_size "${file}") bytes)"
			else
				note=" (binary, $(file_size "${file}") bytes)"
			fi
		fi
		echo "- ${what}: \`debian/${path}\`${note}"
	done
}

## Print the git commit of repository $1, with -dirty if the paths $2... have
##  uncommitted changes, also new files. Without paths, it is never dirty.
git_commit() {
	local repo=$1 commit
	shift
	commit=$(git -c safe.directory='*' -C "${repo}" rev-parse HEAD 2>/dev/null) || { echo "unknown"; return; }
	[[ $# -gt 0 && -n $(git -c safe.directory='*' -C "${repo}" status --porcelain -- "$@" 2>/dev/null) ]] \
		&& commit+="-dirty"
	echo "${commit}"
}

## Print the first 12 digits of commit $1, with its -dirty suffix
short_commit() {
	if [[ $1 == *-dirty ]]; then
		echo "${1:0:12}-dirty"
	else
		echo "${1:0:12}"
	fi
}

## Versioned ehooks directories, as the overlay looks them up (docs/ehooks.md):
##  for OVERLAY_PKG="ehooks/www-client/firefox:rapid", the overlay uses
##  firefox-160:rapid (or firefox-160.0:rapid, firefox-160) for Firefox 160 and
##  firefox:rapid for the other versions. An OVERLAY_PKG that already names a
##  version (ehooks/mail-client/thunderbird-153) is used as it is.

## Print the name and the slot (":rapid" or nothing) of the OVERLAY_PKG that the
##  loaded package declares, or fail if it cannot have versioned directories.
ehooks_name_slot() {
	local declared=${OVERLAY_PKG_DECLARED:-${OVERLAY_PKG:-}} name slot=
	name=${declared%%:*}
	[[ ${declared} == *:* ]] && slot=":${declared#*:}"
	[[ ${declared} == ehooks/* && ! ${name##*/} =~ -[0-9][0-9.]*$ ]] || return 1
	echo "${name} ${slot}"
}

## Print the versioned ehooks directories of the loaded package ($1: the
##  overlay directory), relative to it and sorted.
versioned_ehooks_dirs() {
	local overlay=$1 name slot dir
	read -r name slot < <(ehooks_name_slot) || return 0
	for dir in "${overlay}/${name}"-[0-9]*; do
		[[ -d ${dir} ]] || continue
		dir=${dir#"${overlay}"/}
		[[ ${dir#"${name}"} =~ ^-[0-9][0-9.]*(${slot})?$ ]] && echo "${dir}"
	done | LC_ALL=C sort
}

## Set OVERLAY_PKG of the loaded package to the most specific ehooks directory
##  for the upstream part of version $2 ($1: the overlay directory), in the
##  order of the overlay: firefox-160.0.1:rapid, firefox-160.0.1, ...,
##  firefox-160:rapid, firefox-160, then the declared OVERLAY_PKG. The declared
##  one stays in OVERLAY_PKG_DECLARED for the input hash.
resolve_overlay_pkg() {
	local overlay=$1 version=${2#*:} name slot candidate
	OVERLAY_PKG_DECLARED=${OVERLAY_PKG_DECLARED:-${OVERLAY_PKG:-}}
	read -r name slot < <(ehooks_name_slot) || return 0
	[[ ${version} =~ ^[0-9]+(\.[0-9]+)* ]] || return 0
	version=${BASH_REMATCH[0]}
	while [[ -n ${version} ]]; do
		for candidate in "${name}-${version}${slot}" "${name}-${version}"; do
			if [[ -d ${overlay}/${candidate} ]]; then
				OVERLAY_PKG=${candidate}
				return 0
			fi
		done
		if [[ ${version} == *.* ]]; then
			version=${version%.*}
		else
			version=
		fi
	done
}

## Print the input hash of a loaded package ($1: the overlay directory). It
##  covers everything the build uses besides the Ubuntu source. A package whose
##  input hash and Ubuntu version match the staging PPA is not built again. The
##  files are sorted in the C locale, as in CI.
input_hash() {
	local overlay=$1
	{
		echo "format ${FORMAT_VERSION}"
		## Only the series file and directory of this series: a change for
		##  another series does not build the package again
		(cd "${PKG_DIR}" && find . -type f ! -path './series/*' -print0 | LC_ALL=C sort -z | xargs -0 sha256sum)
		if [[ -f ${PKG_DIR}/series/${PKG_SERIES}.sh ]]; then
			(cd "${PKG_DIR}" && sha256sum series/"${PKG_SERIES}".sh)
		fi
		if [[ -d ${PKG_DIR}/series/${PKG_SERIES} ]]; then
			(cd "${PKG_DIR}" && find series/"${PKG_SERIES}" -type f -print0 | LC_ALL=C sort -z | xargs -0 -r sha256sum)
		fi
		local declared=${OVERLAY_PKG_DECLARED:-${OVERLAY_PKG:-}} dir
		if [[ -n ${declared} && -d ${overlay}/${declared}/files ]]; then
			(cd "${overlay}/${declared}"/files && find . -type f -print0 | LC_ALL=C sort -z | xargs -0 sha256sum)
		fi
		## The versioned ehooks directories that resolve_overlay_pkg may pick. A new
		##  or changed one changes the input hash, so the package is built again.
		while read -r dir; do
			echo "${dir}"
			if [[ -d ${overlay}/${dir}/files ]]; then
				(cd "${overlay}/${dir}"/files && find . -type f -print0 | LC_ALL=C sort -z | xargs -0 sha256sum)
			fi
		done < <(versioned_ehooks_dirs "${overlay}")
		if [[ ${#OVERLAY_FILES[@]} -gt 0 ]]; then
			(cd "${overlay}" && sha256sum "${OVERLAY_FILES[@]}")
		fi
		if [[ -d ${REPO_ROOT}/branding ]]; then
			(cd "${REPO_ROOT}"/branding && find . -type f -print0 | LC_ALL=C sort -z | xargs -0 -r sha256sum)
		fi
	} | sha256sum | cut -c1-32
}

## List all packages: the ports in packages/ and the own packages in local/.
list_packages() {
	local dir
	for dir in "${REPO_ROOT}"/packages/*/package.sh "${REPO_ROOT}"/local/*/package.sh; do
		[[ -f ${dir} ]] || continue
		dir=${dir%/package.sh}
		echo "${dir##*/}"
	done
}

## Load the series file of the loaded package, series/<series>.sh, if it has
##  one. It holds what differs in that series, such as a patch that only an
##  older series needs. The directory series/<series>/ holds the port's patches
##  for that series (see port_patch). A file or directory for a series that
##  config.sh does not know stops the build, so that a typo is not ignored.
load_series_file() {
	local file name
	for file in "${PKG_DIR}"/series/*; do
		[[ -e ${file} ]] || continue
		name=${file##*/}
		if [[ -d ${file} ]]; then
			[[ -n ${SERIES_VERSION[${name}]:-} ]] \
				|| die "${file}: not a series of config.sh (series/<series>/)."
		else
			[[ ${name} == *.sh && -n ${SERIES_VERSION[${name%.sh}]:-} ]] \
				|| die "${file}: not a series of config.sh (series/<series>.sh)."
		fi
	done
	if [[ -f ${PKG_DIR}/series/${PKG_SERIES}.sh ]]; then
		source "${PKG_DIR}/series/${PKG_SERIES}.sh"
	fi
}

## Change the base of the relations with a G Unity⁷ version, such as
##  eog (>= 50.3-1a+gu7) and eog (<< 50.3-1a+gu7), in the control files $@ to
##  the one that RELATION_BASES (series/<series>.sh) gives for their package:
##  the base of the port in another series. A package that none of the files
##  has a relation with stops the build, so that an entry is not left over.
relation_bases() {
	local package base name pattern file found
	for package in "${!RELATION_BASES[@]}"; do
		base=${RELATION_BASES[${package}]}
		name=$(sed 's/[.+]/\\&/g' <<< "${package}")
		pattern="(^|[[:space:],|])${name} [(](>=|<<) [^)]*[+]${VERSION_TAG}[)]"
		found=
		for file in "$@"; do
			grep -Eq -- "${pattern}" "${file}" || continue
			sed -E -i "s#${pattern}#\\1${package} (\\2 ${base}+${VERSION_TAG})#g" "${file}" || return 1
			found=1
		done
		[[ -n ${found} ]] || { ewarn "RELATION_BASES: no relation of ${package} with a ${VERSION_TAG} version."; return 1; }
	done
}

## Print the port's file that replaces the overlay patch $1 of the loaded
##  package, relative to the repository: series/<series>/$1 for the series of
##  the build, or patches/$1 for all series. Print nothing if the port has none.
port_patch() {
	local dir
	for dir in "series/${PKG_SERIES}" patches; do
		if [[ -f ${PKG_DIR}/${dir}/$1 ]]; then
			echo "${PKG_DIR#"${REPO_ROOT}"/}/${dir}/$1"
			return
		fi
	done
}

## Load the port packages/$1/package.sh or the own package local/$1/package.sh
##  into the current shell for series $2 (default: the first one of SERIES),
##  then its series file (see load_series_file). For an own package, LOCAL=1 is
##  set, and its source is the rest of local/$1 without series/.
load_package() {
	local pkg=$1 file
	PKG_SERIES=${2:-${SERIES[0]}}
	[[ -n ${SERIES_VERSION[${PKG_SERIES}]:-} ]] || die "Unknown series ${PKG_SERIES}, see config.sh."

	unset OVERLAY_PKG OVERLAY_PKG_DECLARED UBUNTU_SRC UBUNTU_SERIES DEBIAN_SUITE SOURCE_NAME GROUP PATCH_MODE LOCAL HOLD \
		DSC_SHA256
	PATCHES=()
	OVERLAY_FILES=()
	OVERLAY_FOLLOW=()
	DEBIAN_REPLACES=()
	unset RELATION_BASES
	declare -gA RELATION_BASES=()
	unset -f debian_edit src_edit local_prepare

	if [[ -f ${REPO_ROOT}/local/${pkg}/package.sh ]]; then
		PKG_DIR="${REPO_ROOT}/local/${pkg}"
		file="${PKG_DIR}/package.sh"
		source "${file}"
		load_series_file
		LOCAL=1
		SOURCE_NAME=${pkg}
		PATCH_MODE=direct
		return
	fi

	PKG_DIR="${REPO_ROOT}/packages/${pkg}"
	file="${PKG_DIR}/package.sh"
	[[ -f ${file} ]] || die "Package ${pkg} not found in packages/ or local/."
	source "${file}"
	load_series_file

	[[ -n ${OVERLAY_PKG} ]] || die "${file}: OVERLAY_PKG is not set."
	[[ -n ${UBUNTU_SRC} ]] || die "${file}: UBUNTU_SRC is not set."
	SOURCE_NAME=${SOURCE_NAME:-${UBUNTU_SRC}}
}
