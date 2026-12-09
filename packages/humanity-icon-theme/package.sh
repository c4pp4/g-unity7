OVERLAY_PKG="x11-themes/humanity-icon-theme"
UBUNTU_SRC="humanity-icon-theme"
GROUP="desktop"

debian_edit() {
	# Humanity inherits AdwaitaLegacy (src_edit) #
	sed -i -e "s/^\( *\)adwaita-icon-theme,$/&\n\1adwaita-icon-theme-legacy,/" debian/control || return 1
	grep -q "^ *adwaita-icon-theme-legacy,$" debian/control || return 1
}

src_edit() {
	# Add AdwaitaLegacy icons support #
	sed -i "s/Inherits=/Inherits=AdwaitaLegacy,/" Humanity/index.theme || return 1
	grep -q "^Inherits=AdwaitaLegacy," Humanity/index.theme || return 1

	# Fix unity-control-center printers panel icon #
	# 'printer' resolves to printer-symbolic from ubuntu-mono-* and Yaru-*-dark, #
	# because GThemedIcon adds -symbolic fallbacks. 'printers' has no symbolic variant #
	ln -s printer.svg Humanity/devices/48/printers.svg || return 1
}
