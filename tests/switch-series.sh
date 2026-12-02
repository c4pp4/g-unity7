#!/bin/bash
## Switch an Ubuntu container to a newer series: its apt sources, then an
##  upgrade. Docker has an image of a new series only some time after the
##  series starts, so the test containers (tests/staging, tests/cleanup) start
##  from ubuntu:26.10 and switch to the series that they test. A container of
##  the series stays as it is. As root, in a container only:
##
##    tests/switch-series.sh <series>

set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
series=${1:?usage: switch-series.sh <series>}
codename() {
	(. /etc/os-release && echo "${VERSION_CODENAME}")
}
current=$(codename)
[[ ${current} != "${series}" ]] || exit 0
[[ -e /.dockerenv || -e /run/.containerenv ]] || { echo "switch-series.sh: only in a container" >&2; exit 1; }
sources=/etc/apt/sources.list.d/ubuntu.sources
grep -q "^Suites: ${current}\b" "${sources}" || { echo "switch-series.sh: ${sources} has no ${current}" >&2; exit 1; }
sed -i "/^Suites:/s/\b${current}\b/${series}/g" "${sources}"
for i in 1 2 3; do
	apt-get update -qq && break
	[[ ${i} -lt 3 ]] || exit 1
	sleep 60
done
apt-get dist-upgrade -y -qq -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold >/dev/null
[[ $(codename) == "${series}" ]] || { echo "switch-series.sh: the container is still $(codename)" >&2; exit 1; }
echo "switch-series.sh: switched the container from ${current} to ${series}"
