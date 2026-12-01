OVERLAY_PKG="ehooks/mate-extra/mate-utils"
UBUNTU_SRC="mate-utils"
GROUP="desktop"

PATCHES=(
	add-unity-list.patch
	use-ubuntu-help.patch
)

src_edit() {
	local file files=(
		baobab/data/mate-disk-usage-analyzer.desktop.in.in
		gsearchtool/data/mate-search-tool.desktop.in
		logview/data/mate-system-log.desktop.in.in
		mate-dictionary/data/mate-dictionary.desktop.in.in
		mate-disk-image-mounter/data/mate-disk-image-mounter.desktop.in
		mate-screenshot/data/mate-screenshot.desktop.in
	)

	# Show the launchers in Unity. Upstream shows them only in MATE; Gentoo's #
	#  mate-utils ebuild removes OnlyShowIn #
	sed -i -e 's/^OnlyShowIn=MATE;$/OnlyShowIn=MATE;Unity;/' "${files[@]}" || return 1
	for file in "${files[@]}"; do
		grep -qx 'OnlyShowIn=MATE;Unity;' "${file}" || return 1
	done
}
