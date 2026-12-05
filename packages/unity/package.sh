OVERLAY_PKG="unity-base/unity"
UBUNTU_SRC="unity"
GROUP="desktop"

## The ebuild's default USE flags: -classic-dash -classic-launcher -classic-panel
##  +hud -systray -bfb2013 -bfb2023 +uwidgets, so disable-hud.diff is not needed.
##  lockscreen-spawn-panel-service-without-systemd.patch is only for sessions
##  without systemd --user (OpenRC), and so is the ebuild's removal of
##  "killall -9 unity-panel-service" in UnityCore/DBusIndicators.cpp.
##  set-desktop-name.patch in packages/unity/patches is a variant that names the
##  desktop G Unity⁷ Desktop.
PATCHES=(
	add-nemo-support.patch
	add-unity-version-xml.patch
	draw-rounded-shadow-around-menus.patch
	fix-dash-preview-thumbnails.patch
	fix-invalid-escape-sequences.patch
	fix-recently-used-tracking-for-DBusActivatable-apps.patch
	follow-gtk-theme-set-after-start.patch
	prevent-compiz-segfault-by-guarding-pthread_join.patch
	prevent-duplicate-reboot-shutdown-dialog.patch
	redraw-centered-title-when-menus-show-or-hide.patch
	redraw-title-bar-when-menus-change.patch
	remove-all-code-related-to-online-search.patch
	revert-unwanted-ubuntu-unity-changes.patch
	set-desktop-name.patch
	dash-and-hud-border-fixes.patch
	transparent-panel-fixes.patch
)

debian_edit() {
	local f

	# Ubuntu's compiz-dev was built with CMake 4.2 and installs FindCompiz.cmake #
	#  into /usr/share/cmake-4.2/Modules, where CMake 4.3 does not find it #
	sed -i \
		-e "s/^\( *\)compiz-dev (>= [^)]*),$/\1compiz-dev (>= 1:0.9.14.2+25.10.20250930-0ubuntu3+gu7),/" \
		debian/control || return 1
	grep -q "^ *compiz-dev (>= 1:0.9.14.2+25.10.20250930-0ubuntu3+gu7),$" debian/control || return 1

	# The release shown in unity-control-center's Details panel (add-unity-version-xml.patch) #
	sed -i \
		-e "s/^cmake_options += -DENABLE_UNIT_TESTS=OFF$/&\ncmake_options += -DUNITY_RELEASE=\"${series_version} ${series^}\"/" \
		debian/rules || return 1
	grep -Fqx "cmake_options += -DUNITY_RELEASE=\"${series_version} ${series^}\"" debian/rules || return 1
	echo "usr/share/unity/unity-version.xml" >> debian/unity.install || return 1

	# Hide the lock screen logo, and the Dash and HUD border, with the images #
	#  that the ebuild installs without USE=classic-dash (its dash_sheen.png #
	#  would replace Unity's 1x1 one, which the Launcher and the panel draw too) #
	install -d debian/g-unity7 || return 1
	install -m 644 "${FILESDIR}"/branding/empty_cof.png debian/g-unity7/lockscreen_cof.png || return 1
	for f in bottom_border_tile bottom_left_corner bottom_left_corner_mask bottom_right_corner left_tile \
		right_border_tile top_edge top_right_corner top_right_corner_mask top_tile; do
		install -m 644 "${FILESDIR}/resources/dash_${f}.png" debian/g-unity7/ || return 1
	done
	rules_add_target execute_after_dh_install \
		"install -m 644 debian/g-unity7/*.png debian/libunity-core-6.0-9/usr/share/unity/icons/" || return 1

	# The autostart file is not executable, as the ebuild installs it #
	#  (systemd warned at every login that it is marked executable) #
	sed -i \
		-e "s:install -Dm755 uwidgets/uwidgets-runner.desktop :install -Dm644 uwidgets/uwidgets-runner.desktop :" \
		debian/rules || return 1
	grep -Fq "install -Dm644 uwidgets/uwidgets-runner.desktop " debian/rules || return 1
	# dpkg keeps the mode of an existing conffile on upgrade, so the file #
	#  that Ubuntu installed executable stays executable #
	[[ ! -e debian/unity-uwidgets.postinst ]] || return 1
	printf '%s\n' \
		'#!/bin/sh' \
		'set -e' \
		'' \
		'if [ "$1" = configure ] && [ -x /etc/xdg/autostart/uwidgets-runner.desktop ]; then' \
		'	chmod a-x /etc/xdg/autostart/uwidgets-runner.desktop' \
		'fi' \
		'' \
		'#DEBHELPER#' \
		> debian/unity-uwidgets.postinst || return 1
}

src_edit() {
	# Tweak preview width #
	sed -i \
		-e "/preview_width =/{s/770/700/}" \
		unity-shared/PreviewStyle.cpp || return 1
	grep -Fq "const RawPixel preview_width = 700_em;" unity-shared/PreviewStyle.cpp || return 1

	# Set up the default applications of the Unity launcher. GNOME Software, #
	#  which g-unity7-desktop recommends, and the live ISO installer stay #
	sed -i \
		-e "s/org.gnome.Nautilus/nemo/" \
		-e "/firefox/r ${PKG_DIR}/www-clients" \
		data/com.canonical.Unity.gschema.xml || return 1
	grep -Fq "'application://nemo.desktop'" data/com.canonical.Unity.gschema.xml || return 1
	grep -Fq "'application://firefox_firefox.desktop'" data/com.canonical.Unity.gschema.xml || return 1
	grep -Fq "'application://org.gnome.Software.desktop'" data/com.canonical.Unity.gschema.xml || return 1
	grep -Fq "'application://ubiquity.desktop'" data/com.canonical.Unity.gschema.xml || return 1

	# Change ubuntu to unity #
	sed -i \
		-e 's:SESSION=ubuntu:SESSION=unity:g' \
		{data/unity7.conf.in,services/unity-panel-service.conf.in} || return 1
	! grep -Fq "SESSION=ubuntu" {data/unity7.conf.in,services/unity-panel-service.conf.in} || return 1

	sed -i \
		-e 's:ubuntu.session:unity.session:g' \
		-e 's:gnome-session:cinnamon-session:g' \
		tools/{systemd,upstart}-prestart-check || return 1
	grep -Fq "/usr/share/cinnamon-session/sessions/unity.session" tools/systemd-prestart-check || return 1

	# Stop unity-panel-service before the indicator services #
	#  It re-activates them via D-Bus while they are stopping #
	sed -i \
		-e "/^After=/{s/$/ indicator-application.service indicator-bluetooth.service indicator-datetime.service indicator-keyboard.service indicator-messages.service indicator-power.service indicator-printers.service indicator-session.service indicator-sound.service/}" \
		services/unity-panel-service.service.in || return 1
	grep -q "^After=unity7.service indicator-application.service .* indicator-sound.service$" services/unity-panel-service.service.in || return 1

	# unity-gtk-module is replaced by appmenu-gtk-module #
	sed -i \
		-e 's:unity-gtk-module.service ::' \
		data/unity7.service.in || return 1
	! grep -Fq "unity-gtk-module.service" data/unity7.service.in || return 1

	# Use 12px font size for multirange filter option #
	sed -i \
		-e "/const int FONT_SIZE_PX/{s/10/12/}" \
		dash/FilterMultiRangeButton.cpp || return 1
	grep -Fq "const int FONT_SIZE_PX = 12;" dash/FilterMultiRangeButton.cpp || return 1

	# Fix warning: the address of ‘nux::Event::text’ will never be NULL #
	sed -i \
		-e "s/event->text && //" \
		a11y/unity-util-accessible.cpp || return 1

	# Remove upstart integration #
	sed -i "/[Uu]pstart/d" lockscreen/LockScreenController.{cpp,h} || return 1
}
