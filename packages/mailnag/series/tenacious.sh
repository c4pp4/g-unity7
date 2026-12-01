## mailnag 2.2.0-4 removes the use of the imp module itself (Debian's
##  zombie_imp.patch), so replace-removed-imp-module.patch is left out, as in
##  the overlay's ebuild for 27.04
PATCHES=(
	handle-glib-exception-in-conntest.patch
	fix-notification-icon.patch
)
