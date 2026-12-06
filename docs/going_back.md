# Going back to Ubuntu Unity

`ppa-purge` reinstalls the Ubuntu versions of the packages from the PPA and
removes the packages that only the PPA has, such as `g-unity7-desktop`:

```
sudo apt install ppa-purge
sudo ppa-purge ppa:c4pp4/g-unity7
```

Firefox and Thunderbird go back to the Ubuntu packages, which install the
snaps. The files that only the G Unity⁷ packages have in `/etc`, such as their
X session scripts, go with them. The configuration files of `g-unity7-apt-pin`
stay until `sudo apt purge g-unity7-apt-pin`; without the PPA, they change
nothing.

`ppa-purge` does not reinstall the packages that `g-unity7-cleanup` removed.
Reinstall them with the task of Ubuntu Unity, remove the packages that only
G Unity⁷ needed, then restart:

```
sudo apt install ubuntu-unity-desktop
sudo apt autoremove --purge
sudo reboot
```

`apt autoremove` keeps the packages that an installed package depends on,
recommends or suggests. Eye of GNOME, Evince, MATE Terminal and Synaptic
therefore stay: Nemo suggests Eye of GNOME and Evince,
libfile-desktopentry-perl recommends a terminal, and Software Updater and apt
list Synaptic as an alternative and a suggestion. Remove the ones you do not
want:

```
sudo apt purge eog evince mate-terminal synaptic
sudo apt autoremove --purge
```

Before upgrading to the next Ubuntu release, go back to the Ubuntu packages with
`ppa-purge` until the PPA has packages for that release. The upgrade disables
the PPA but keeps its packages, and many of them have the same or a higher
version than the packages of the new release.
