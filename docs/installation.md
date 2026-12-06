# Installation

The packages are for amd64.

G Unity⁷ replaces Ubuntu Unity 26.10, and installing it on Ubuntu Unity is the
supported way. On a minimal system, apt also installs packages that G Unity⁷
does not need, such as Nautilus and GNOME Terminal.

On Ubuntu Unity:

```
sudo add-apt-repository ppa:c4pp4/g-unity7
sudo apt install g-unity7-desktop
sudo apt full-upgrade
```

`g-unity7-desktop` installs `g-unity7-apt-pin`, which makes apt prefer the PPA
packages to the Ubuntu ones. `apt install` only upgrades the packages that
`g-unity7-desktop` needs. `apt full-upgrade` upgrades the other installed
packages that G Unity⁷ changes, such as Compiz and GTK 3.

An Ubuntu security update of a package that G Unity⁷ changes arrives with its
rebuild in the PPA. unattended-upgrades installs the updates of the PPA
automatically, like the Ubuntu security updates.

Then run:

```
sudo g-unity7-cleanup
```

It works like Gentoo's `emerge --depclean`. apt keeps the applications that are
already installed and every installed alternative of a relation such as
`vlc | showtime`. It also does not install the first alternative when another
one is installed, for example Evince from `evince | atril | papers` when Atril
is installed. For each `g-unity7-desktop` application with several installed
alternatives, `g-unity7-cleanup` asks which one to keep. The first alternative
is recommended and offered for installation, and you can also install another
one.

If you are coming from Ubuntu Unity, it also removes the packages that G Unity⁷
replaces. The Ubuntu Unity installer marks its applications as manually
installed, so `apt autoremove` never removes them. It also removes
packages of the Ubuntu Unity image that G Unity⁷ does not use: Fcitx 4, which
the installer leaves from the live system, with the KDE Frameworks it pulls in
(G Unity⁷ uses IBus), Kvantum, the Qt style of the installer, and the
libraries of the installer. It removes the
mount units of snap revisions that are not installed, which fail at every
boot, and the configuration files of PulseAudio, which PipeWire replaces
and whose autostart file remains. Other desktops, such as GNOME, are not
removed. `g-unity7-cleanup` shows all changes and asks
before making them. `g-unity7-cleanup --dry-run` only shows them. To keep a
package that it would remove, run `sudo g-unity7-cleanup --keep <package>`.

Ubuntu installs Firefox and Thunderbird as snaps. `g-unity7-cleanup` offers the
PPA packages with Unity's global menu instead, built from the Debian sources:
Firefox with the monthly releases and Thunderbird as the ESR, as Debian
unstable has them. It copies the snap profiles without replacing existing
ones, installs the language packages of the system's languages and removes the
snaps. A snap stays if a newer version used one of its profiles, because
Firefox and Thunderbird do not open such a profile. The Firefox package
catches up with the snap, while the Thunderbird snap has the monthly releases;
`man g-unity7-cleanup` describes how to move its data by hand. If you keep the
snaps, `g-unity7-apt-pin` keeps them too. If the snap is not installed,
`g-unity7-cleanup` offers the PPA package as well. A Firefox or Thunderbird
package from another source, such as Mozilla's APT repository, stays.

Finally, restart the computer:

```
sudo reboot
```

The running session still uses the old versions of Unity, Compiz and GTK 3.
The login screen and services such as PipeWire, which replaces PulseAudio on
Ubuntu Unity, start with the new packages only after a restart.
