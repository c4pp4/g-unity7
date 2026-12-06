# Versions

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
