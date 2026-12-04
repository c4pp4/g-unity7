OVERLAY_PKG="ehooks/x11-misc/zim"
UBUNTU_SRC="zim"

debian_edit() {
	local icon theme

	# Yaru panel icons #
	install -d debian/g-unity7 || return 1
	cp -r "${FILESDIR}"/icons debian/g-unity7/ || return 1
	# Debian has no install or links file; one that it adds must not be replaced #
	[[ ! -e debian/zim.install && ! -e debian/zim.links ]] || return 1
	echo "debian/g-unity7/icons usr/share/" > debian/zim.install || return 1

	# The panel looks for the zim-panel icon before zim 0.77.0 and for #
	#  org.zim_wiki.Zim-panel since then. zim installs its ubuntu-mono icons #
	#  as zim-panel, and the overlay names its Yaru icons for zim 0.77 #
	if dpkg --compare-versions "${ubuntu_version}" lt 0.77.0; then
		for icon in debian/g-unity7/icons/*/*/panel/org.zim_wiki.Zim-panel.svg; do
			[[ -e ${icon} ]] || return 1
			icon=usr/share/${icon#debian/g-unity7/}
			echo "${icon} ${icon%/*}/zim-panel.svg" >> debian/zim.links || return 1
		done
	else
		for theme in ubuntu-mono-dark ubuntu-mono-light; do
			echo "usr/share/icons/${theme}/apps/22/zim-panel.svg usr/share/icons/${theme}/apps/22/org.zim_wiki.Zim-panel.svg" \
				>> debian/zim.links || return 1
		done
	fi
}
