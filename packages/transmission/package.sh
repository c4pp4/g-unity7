OVERLAY_PKG="ehooks/net-p2p/transmission"
UBUNTU_SRC="transmission"
GROUP="desktop"

## In the order of the ehook. The default WITH_APPINDICATOR=AUTO enables the tray
##  icon of add-appindicator-support.patch, with libdbusmenu-glib from
##  libayatana-appindicator3-dev.
PATCHES=(
	add-appindicator-support.patch
	add-global-menu-support.patch
)

## Ubuntu confines transmission-gtk with the AppArmor profile "transmission-gtk"
##  of the apparmor package (/etc/apparmor.d/transmission), which Gentoo does not
##  have. debian/g-unity7/apparmor-local-transmission-gtk, installed as
##  /etc/apparmor.d/local/transmission-gtk, which the profile includes, allows
##  - /dev/dri with a higher priority than the deny rule of
##    abstractions/transmission-common, without which transmission-gtk exits on
##    X11 (LP: #2162539). The rules can go when Ubuntu releases the fix for the
##    series (apparmor 6.0.0~alpha1-0ubuntu11 in the development series).
##  - the D-Bus messages of the global menu and the tray icon of the patches,
##    which the profile, written for GNOME, does not allow.
##  debian/transmission-gtk.postinst loads the profile again, and
##  debian/transmission-gtk.prerm loads it without the file when ppa-purge
##  replaces this version with the Ubuntu one.

debian_edit() {
	# 03-pre_pkg_preinst.ehooks: remove StartupWMClass from the installed desktop #
	#  file. Since 4.1.4 it is the Wayland app ID, which does not match the X11 #
	#  window class, so bamf does not match the window #
	rules_add_target --comment "G Unity⁷: StartupWMClass (the Wayland app ID since 4.1.4) does not match the X11 window class" \
		execute_before_dh_install \
		"sed -i -e '/^StartupWMClass=/d' debian/tmp/usr/share/applications/transmission-gtk.desktop" || return 1

	# The additions to the AppArmor profile, and their removal when the Ubuntu #
	#  version replaces this one (ppa-purge) #
	rules_add_target --comment "G Unity⁷: additions to the AppArmor profile of transmission-gtk" \
		execute_after_dh_install \
		"install -D -m 644 debian/g-unity7/apparmor-local-transmission-gtk debian/transmission-gtk/etc/apparmor.d/local/transmission-gtk" \
		|| return 1
	prerm_remove_on_downgrade transmission-gtk /etc/apparmor.d/local/transmission-gtk || return 1
}

src_edit() {
	# 02-pre_src_prepare.ehooks: the progress bar of downloading torrents in the #
	#  accent color of the theme (orange in Yaru) instead of blue, like the #
	#  other progress bars. Yaru fills a selected row with the accent, so the #
	#  bar gets a white border there (files/transmission-ui.css) #
	sed -i \
		-e "s/^\(@define-color tr_transfer_down_color\) .*;$/\1 @theme_selected_bg_color;/" \
		gtk/transmission-ui.css || return 1
	grep -Fqx "@define-color tr_transfer_down_color @theme_selected_bg_color;" gtk/transmission-ui.css || return 1
	cat "${FILESDIR}"/transmission-ui.css >> gtk/transmission-ui.css || return 1
}
