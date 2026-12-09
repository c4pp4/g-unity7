# Changes from Ubuntu Unity

## System

- PipeWire instead of PulseAudio, as in Ubuntu.
- The HUD uses Qt 6 instead of Qt 5, and GTK applications replace the Lomiri
  apps, which use Qt 5 and QML: GNOME Calculator and MATE Terminal, and Nemo as
  the only file manager.

## Session

- Startup Applications to choose the applications that start on login.
- The indicators and the settings daemon start as systemd user units of the
  session.
- One confirmation dialog for restart and shutdown, Unity's logout dialog also
  for Ctrl+Alt+Del, and fixes in the indicators, Zeitgeist and the settings
  daemon that could delay the logout.
- The power button asks what to do instead of suspending, and the computer no
  longer suspends after 20 minutes on AC power.
- The login screen can use the sound card again after a logout.
- The language and regional formats chosen in Language Support apply after the
  next login.
- The regional formats apply also when systemd starts the settings daemon.
- The Dash lists all recently used files and applications: Zeitgeist no longer
  drops files together with the launches of the applications that start on
  login, and Unity reports the applications that start through D-Bus
  activation.
- The automount helper no longer crashes after unlocking when a drive was
  attached while the screen was locked.

## Unity

- Ubuntu Unity's changes to the panel padding, the Dash and Launcher icon
  sizes, the Dash preview, drag and drop, and the icon desaturation with the
  HUD are reverted.
- Menus with rounded corners and shadows; the title bar is redrawn when an
  application changes its menus, and a centered window title no longer stays
  partly visible next to them.
- Unity follows the GTK theme also when the settings daemon sets it after the
  start.
- The panel blurs the background whenever it is transparent; the Dash and HUD
  borders follow the Launcher position and auto-hide.
- Dash previews with the thumbnails of all thumbnailers, such as
  ffmpegthumbnailer.
- Compiz no longer freezes the desktop when Chromium, Chrome or Kodi leave
  fullscreen video with proprietary drivers, and no longer crashes in Unity's
  thumbnail generator.

## Nemo

- The Trash and drive icons in the Launcher know the Nemo windows that show
  their location: an open Trash window belongs to the Trash icon instead of
  showing up as another running Nemo.
- In the Launcher: bookmarks in its quicklist and a progress bar on its icon
  during copies.
- Desktop icons are no longer placed under the Launcher at login.
- Compress and extract with Engrampa instead of File Roller in the context
  menu.
- Small icons, and context menus without Open as Root, Add to Favorites and the
  permanent Delete.

## Indicators

- Sound: playlists stay up to date, uninstalled players disappear, and the icon
  of the volume notification follows the volume.
- Keyboard: IBus only, without Fcitx 4 and the KDE Frameworks it pulls in.
- Appearance: more accent colors, and it follows icon theme changes.
- Session: Unity Help opens the Unity help; Show my name shows the user name in
  the panel, and the logged-in user is marked.

## Dash lenses and scopes

- The music, photo and video lenses and the Audacious, calculator and bookmark
  scopes, which Ubuntu Unity does not install; Ubuntu no longer has the
  Audacious and bookmark scopes.
- Firefox and Chromium bookmarks, also from the snap profiles.
- Music and photo results follow the Rhythmbox and Shotwell libraries; photos
  are sorted by date, without trashed or missing ones, Show in Folder opens
  Nemo, the Older filter finds the photos without a date, and the photo lens no
  longer crashes.
- The video lens finds the videos in the Videos folder and shows Nemo's
  thumbnails.
- Fixed Audacious and calculator scopes; the calculator also works with MATE
  Calculator.
- No leftovers of the online search, which Ubuntu removed: no hint in the Dash,
  no setting in Unity and the scopes, no Search tab in Security & Privacy and
  no options in Unity Tweak Tool.
- No leftovers of the Software Center, which no longer exists: no Sources
  filter and no suggestions of applications to install.
- The file size filter has no 1 KB option, and its 100 KB option works in the
  Dash home.

## Unity Control Center

- Appearance: more themes and accent colors, backgrounds with a dark variant, a
  faster background list, and no mate-screenshot screenshots among the
  backgrounds.
- Sharing: personal file sharing and media sharing, whose services come with it
  and start only when they are enabled in the panel.
- Network: the hotspot button shows its state.
- It no longer crashes when the Network panel opens after Security & Privacy.
- The idle delay of Brightness & Lock takes effect with cinnamon-session.
- The overview highlights the hovered and the selected item, and the Wacom
  Tablet panel has a colored icon like the other panels.
- Details shows the G Unity⁷ release; Déjà Dup, Online Accounts and Unity Tweak
  Tool appear among the panels, Printers only once, and Calendar and Contacts
  open the Online Accounts panel.
- Unity Tweak Tool: the large cursor option uses Unity's cursor scale, and X
  applications use the selected cursor theme.

## Login screen

- Unity Greeter instead of LightDM GTK Greeter.
- The password box resizes correctly, and the greeter quits when the session
  starts on another console.
- Notifications are shown, the keyboard layout matches the indicator, and the
  sound indicator uses the volume and player of the selected user.

## Applications

- Eye of GNOME instead of Eye of MATE, Evince instead of Atril, the MATE
  utilities instead of GNOME Screenshot, and Resources as the only system
  monitor.
- Also installed: GNOME Calendar, Contacts, Characters, Fonts, Maps and
  Weather, Déjà Dup, 14 more GNOME games, dconf Editor, Synaptic, CompizConfig
  Settings Manager and the Unity help.
- Not installed: XTerm, Light Locker, Xfwm4, Vala Panel AppMenu,
  notification-daemon, GNOME System Tools, whose Date and Time and Users and
  Groups duplicate panels of Unity Control Center, and GDebi, whose
  recommendations pull in the build tools.
- Global menu in Firefox and Thunderbird, built from the Debian sources instead
  of the snaps, and in Eye of GNOME, Evince and Transmission (GTK 4, with its
  tray icon).
- Eye of GNOME shows the file name only once, and GTK applications keep the
  title in their window when Unity always shows the menus instead of it.
- Media keys for Audacious and Rhythmbox; Audacious shows its status icon and
  notifications from the first run.
- MATE Terminal is the default terminal, with a quicklist; the MATE screenshot,
  search and other utilities appear in the Dash, and the screenshot tool has a
  quicklist.
- The screenshot and calculator shortcuts start the installed MATE or GNOME
  application.
- Notifications of the network applet and Evolution reminders through
  notify-osd, which starts with the Unity session.
- GTK 4 applications no longer crash with IBus when a window closes.
- File dialogs list folders first and open in the current folder instead of
  Recent.

## Optional applications

`g-unity7-desktop` suggests Diodon and Mailnag. They and Zim come from the PPA
when you install them.

- Diodon, the clipboard manager, works from its first run and shows the icons
  of copied files.
- Mailnag, the mail notifier, loads its plugins with the current Python, shows
  its notification icon and no longer stops checking mail when its connection
  test fails.
- Zim, the desktop wiki, has a panel icon for Yaru and its dark variant.

## Look

- Yaru with the Bark and Viridian accent colors.
- The download progress bar of Transmission in the accent color, like the other
  progress bars.
- The dark style also for GTK 4 applications.
- The Ubuntu font and Ubuntu Mono with subpixel antialiasing, instead of
  Adwaita Sans and Ubuntu Sans Mono.
- The Ubuntu sound theme instead of Yaru.
- The G Unity⁷ name and logo.

## Translations

- Startup Applications, Security & Privacy, the appearance and notification
  indicators, the session shortcuts, the screenshot quicklist, the Unity Help
  launcher, and the Network and Sharing panels, which Ubuntu's language packs
  do not translate.

## Updates

- Ubuntu's security updates arrive in rebuilt packages, also through
  unattended-upgrades.
