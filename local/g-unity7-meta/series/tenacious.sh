## The ports of these packages have other base versions in Ubuntu 27.04 than
##  in 26.10, for which debian/control is written. tests/staging/check.sh checks
##  the relations of a series that CI uploads.
RELATION_BASES=(
	[cinnamon-session]=6.6.4-2a
	[eog]=50.4-1a
	[evince]=49~alpha-2ubuntu4
	[gnome-calendar]=51.0-1build1
	[gnome-contacts]=51.0-1a
	[mailnag]=2.2.0-4a
	[network-manager-applet]=1.36.0-5ubuntu1
	[rhythmbox]=3.5.1-1ubuntu1
	[transmission-gtk]=4.1.4+dfsg-1ubuntu1
)
