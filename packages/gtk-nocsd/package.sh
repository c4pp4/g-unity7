OVERLAY_PKG="x11-misc/gtk-nocsd"
UBUNTU_SRC="gtk-nocsd"
GROUP="desktop"

## keep-the-corner-radius-of-menu-windows.patch: GTK publishes the corner
##  radius of a menu window to Unity, which draws the shadow of the menu with it
##  (unity, yaru-theme), and the CSS of gtk-nocsd removed the radius. The
##  ebuild's 51-gtk-nocsd preloads the library in the X session on Gentoo;
##  Ubuntu's libgtk-nocsd0 does it in /usr/lib/environment.d/50-gtk-nocsd.conf.
## check-header-titles-again-when-the-window-title-changes.patch: gtk-nocsd
##  hides a header title that the window title already shows, also when the
##  application sets the window title after the header title, as Eye of GNOME
##  does.
## keep-header-titles-when-unity-shows-the-menus-instead.patch: the header
##  title stays when Unity always shows the menus instead of the window title,
##  in the panel for a maximized window or in the titlebar with integrated
##  menus.
PATCHES=(
	keep-the-corner-radius-of-menu-windows.patch
	check-header-titles-again-when-the-window-title-changes.patch
	keep-header-titles-when-unity-shows-the-menus-instead.patch
)

debian_edit() {
	# The patches add functions and variables, which the library exports and #
	#  Ubuntu's symbols file does not list. Fail only when a symbol of the #
	#  file disappears, as dpkg-gensymbols does by default #
	sed -i -e "s/^export DPKG_GENSYMBOLS_CHECK_LEVEL = 4$/export DPKG_GENSYMBOLS_CHECK_LEVEL = 1/" debian/rules || return 1
	grep -qx "export DPKG_GENSYMBOLS_CHECK_LEVEL = 1" debian/rules || return 1
}
