OVERLAY_PKG="x11-themes/ubuntu-themes"
GROUP="desktop"
UBUNTU_SRC="ubuntu-themes"

debian_edit() {
	# Show the input-tablet icon of AdwaitaLegacy for csd-wacom, the icon of #
	#  the Wacom panel of unity-control-center, in the icon themes of Ambiance #
	#  and Radiance; Yaru and the other themes take csd-wacom from hicolor #
	sed -i \
		-e "/^Package: ubuntu-mono$/,/^$/s/^Depends: adwaita-icon-theme,$/&\n         adwaita-icon-theme-legacy,/" \
		debian/control || return 1
	sed -n "/^Package: ubuntu-mono$/,/^$/p" debian/control \
		| grep -qx "         adwaita-icon-theme-legacy," || return 1
	# Debian has no links file; one that it adds must not be replaced #
	[[ ! -e debian/ubuntu-mono.links ]] || return 1
	local theme
	for theme in ubuntu-mono-dark ubuntu-mono-light; do
		echo "usr/share/icons/AdwaitaLegacy/48x48/legacy/input-tablet.png usr/share/icons/${theme}/apps/48/csd-wacom.png" \
			>> debian/ubuntu-mono.links || return 1
	done
}

src_edit() {
	## Add nemo nautilus-like theme ##
	cat "${FILESDIR}"/nemo.css >> \
		Ambiance/gtk-3.20/apps/nemo.css || return 1

	## Add widget fixes ##
	cat "${FILESDIR}"/gtk-widgets.css >> \
		Ambiance/gtk-3.20/gtk-widgets.css || return 1

	## Add customized drop-down menu icon as "go-down-symbolic", ##
	##   the one from Adwaita theme is too dark since v3.30 ##
	cp -r "${FILESDIR}"/go-down-icon/. . || return 1

	## Add Ambiance indicator-notifications icons ##
	cp -r "${FILESDIR}"/indicator-notifications/. . || return 1
	[[ -f ubuntu-mono-dark/apps/22/indicator-notification-read.svg ]] || return 1
}
