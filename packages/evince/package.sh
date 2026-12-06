OVERLAY_PKG="ehooks/app-text/evince"
UBUNTU_SRC="evince"

## Evince 49 is the port to GTK 4 and libadwaita, and the ehooks are for the
##  GTK 3 versions of Gentoo, so all three patches in packages/evince/patches
##  are ported to it. 03-traditional_menu_bar.patch only exports the menu bar
##  for Unity's panel: libadwaita does not support a menu bar in the window.
## The menu bar translations go into the evince domain, as in the ehook. The
##  language packs of 26.10 have no evince.mo (the template was missing until
##  49~alpha-2ubuntu3.1, LP: #2171416). One in /usr/share/locale-langpack would
##  hide them, and the menu bar would then need its own domain, as in
##  packages/eog.
## Not in the desktop group: g-unity7-desktop has evince only as an
##  alternative, without a G Unity⁷ version.
PATCHES=(
	01-REVERT-remove-goto-bookmark-action-and-bookmark_menu.patch
	02-REVERT-remove-unused-ev_window_get_bookmarks_menu.patch
	03-traditional_menu_bar.patch
)

src_edit() {
	# Menu bar translations (03-traditional_menu_bar.patch) #
	merge_translations "${FILESDIR}"/global-menu-translations-artful.tar.xz || return 1
}
