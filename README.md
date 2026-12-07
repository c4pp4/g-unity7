[![Preview of G Unity⁷ Desktop][preview_image]][preview_image_url]

# G Unity⁷ Desktop

Ubuntu packages of the Unity7 desktop with the patches from the
[gentoo-unity7⬀][overlay] overlay, built for the [`ppa:c4pp4/g-unity7`⬀][ppa]
PPA. The patches are taken from the overlay at build time, so a patch changed in
the overlay is included in the next package version automatically.

The packages are for amd64. G Unity⁷ replaces Ubuntu Unity 26.10, and
installing it on Ubuntu Unity is the supported way:

```
sudo add-apt-repository ppa:c4pp4/g-unity7
sudo apt install g-unity7-desktop
sudo apt full-upgrade
sudo g-unity7-cleanup
sudo reboot
```

- [Installation][installation] (what these commands do)
- [Changes from Ubuntu Unity][changes]
- [Going back to Ubuntu Unity][going_back] (also before upgrading to the next
  Ubuntu release)

---

- [Layout][layout] (the files of this repository)
- [Ports][ports] (`package.sh` and where the sources come from)
- [Versions][versions]
- [Building locally][building]
- [Uploading and promoting][uploading] (the approval issue and the checks)
- [Launchpad and GitHub setup][setup]

[//]: # (LINKS)
[building]: docs/building.md
[changes]: docs/changes.md
[going_back]: docs/going_back.md
[installation]: docs/installation.md
[layout]: docs/layout.md
[overlay]: https://github.com/c4pp4/gentoo-unity7
[ports]: docs/ports.md
[ppa]: https://launchpad.net/~c4pp4/+archive/ubuntu/g-unity7
[preview_image]: https://raw.githubusercontent.com/c4pp4/g-unity7/master/docs/assets/preview.png "Preview of G Unity⁷ Desktop"
[preview_image_url]: https://github.com/c4pp4/g-unity7/blob/master/docs/assets/preview.png
[setup]: docs/setup.md
[uploading]: docs/uploading_and_promoting.md
[versions]: docs/versions.md
