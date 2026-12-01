#!/bin/bash
## Print the series of config.sh as a JSON list for the matrix of the
##  workflows: all of them, or with --upload those that CI uploads (without
##  SERIES_CHECK_ONLY). A series given after the options is checked against
##  that list and printed alone.
##
## Usage: series.sh [--upload] [<series>]

set -euo pipefail
source "$(dirname "$0")"/lib.sh

upload=
[[ ${1:-} == --upload ]] && { upload=1; shift; }
list=()
for series in "${SERIES[@]}"; do
	if [[ -n ${upload} ]] && printf '%s\n' "${SERIES_CHECK_ONLY[@]}" | grep -Fqx -- "${series}"; then
		continue
	fi
	list+=( "${series}" )
done
if [[ -n ${1:-} ]]; then
	printf '%s\n' "${list[@]}" | grep -Fqx -- "$1" || die "Series $1 is not one of: ${list[*]}."
	list=( "$1" )
fi
printf '['
sep=
for series in "${list[@]}"; do
	printf '%s"%s"' "${sep}" "${series}"
	sep=,
done
printf ']\n'
