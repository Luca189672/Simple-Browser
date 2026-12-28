<p align="center"><img src="assets/globe.svg" width="104" alt="Simple Browser globe"></p>
<h1 align="center">Simple Browser</h1>
<p align="center">A quiet two-row browser with WebKit, a blank new tab and Google web search.</p>
<p align="center"><a href="#downloads">Downloads</a> · <a href="#shortcuts">Shortcuts</a> · <a href="linux/ANLEITUNG.txt">Deutsche Anleitung</a> · <a href="#build">Build</a></p>

## Downloads

| Platform | Version 0.5.0 | Status |
| --- | --- | --- |
| Ubuntu / Debian | [Linux package](https://github.com/Luca189672/Simple-Browser/releases/download/v0.5.0/Simple-Browser-Linux.deb) | Main edition, tested on Ubuntu 26.04 |
| Windows 11 x64 | [Windows ZIP](https://github.com/Luca189672/Simple-Browser/releases/download/v0.5.0/Simple-Browser-Windows-x64.zip) | Preview, cross-compiled |
| macOS, Apple silicon and Intel | [macOS ZIP](https://github.com/Luca189672/Simple-Browser/releases/download/v0.5.0/Simple-Browser-macOS.zip) | Preview, packaged on Linux |

[Release notes and SHA-256 checksums](https://github.com/Luca189672/Simple-Browser/releases/tag/v0.5.0)

**Linux** — Open the package with your software installer or run `sudo apt install ./Simple-Browser-Linux.deb` in the download folder. Launch Simple Browser from the applications menu. The package uses the system WebKitGTK 4.1 library. Keep your distribution packages up to date.

**Windows** — Extract the entire ZIP into its own folder. Open **Simple Browser.exe** next to **simple-browser.jar**.

**macOS** — Unzip and move **Simple Browser.app** to Applications. Open it from Finder.

The Windows and macOS previews ask before downloading a matching Azul Zulu 25.0.5.1 JavaFX runtime on first launch (about 100 MiB). The launchers verify the published SHA-256 digest before unpacking it in the current user's application data folder. JavaFX WebView uses WebKit. Neither preview requires a separate Java installation.

**Preview limits** — The shared JavaFX client has been smoke-tested on Linux. We have not run these packages on Windows or macOS hardware. They are unsigned and the Mac app is not notarized. The OS may prevent them from opening. The previews lack the Linux edition's WebKitGTK process sandbox and have no automatic security updates. Use them for testing trusted pages only. Avoid sensitive accounts. Check Releases for new versions. The app interface is in German.

## What's included

| Feature | Linux | Windows / macOS preview |
| --- | :---: | :---: |
| Blank new tabs, Google web search, zoom, fullscreen | ✓ | ✓ |
| Rename, duplicate and reopen tabs | ✓ | ✓ |
| Unload inactive tabs, keep selected tabs awake | ✓ | ✓ |
| Copy Markdown links or all open web addresses | ✓ | ✓ |
| Pin, move, mute and search tabs | ✓ | — |
| Private windows, bookmarks, downloads, print, local files and PDFs | ✓ | — |
| System browser and file associations | ✓ | — |

The Linux edition creates its first web view when you navigate. Links opened in the background wait until you choose their tab. Inactive pages normally unload after a minute. Paused pages on selected video sites can unload after 20 seconds. Choose **Tab wach halten** to keep an important tab loaded. Active media and detected edits usually prevent unloading. An unloaded page reloads when selected and can lose dynamic state, including edits in embedded frames. Closing the app ends the session.

## Shortcuts

Right-click a tab for the context menu. Press **F1** for a quick guide. Use **⌘** in place of **Ctrl** on macOS.

| Keys | Action |
| --- | --- |
| Ctrl + L | Enter an address or search |
| Ctrl + T / W | Open / close a tab |
| Ctrl + Shift + T | Reopen a closed tab |
| Ctrl + Tab | Next tab |
| Alt + ← / → | Back / forward |
| Ctrl + + / − / 0 | Zoom in / out / reset |
| F11 | Fullscreen |
| Ctrl + Shift + C | Copy a Markdown link on Linux |
| Ctrl + Shift + D | Bookmark all web tabs on Linux |
| Ctrl + Shift + A | Search open tabs on Linux |

Try **!w Berlin**, **!yt Linux**, **!gh WebKit**, **!maps Hamburg** or **!img Alpen**. The first word selects the search provider. Plain terms use Google. These shortcuts send the query to the selected service on submission.

## Privacy and updates

Simple Browser has no built-in telemetry, ad blocker or tracker blocker. Websites and search providers can collect data. The Linux app keeps the existing `de.lokal.Browser` profile and desktop ID so upgrades preserve settings, bookmarks and associations. Private windows use temporary website storage. Explicit downloads and saved bookmarks persist. See [the Linux guide](linux/ANLEITUNG.txt) for details.

Desktop preview data lives in `~/.simple-browser`. The downloaded runtime lives under `%LOCALAPPDATA%\SimpleBrowser` on Windows or `~/Library/Application Support/Simple Browser` on macOS. Removing the application does not erase those folders.

## Build

From a clean checkout on Ubuntu, build the Linux package and run the local smoke test in a graphical session.

```sh
sudo apt install python3-gi gir1.2-gtk-3.0 gir1.2-webkit2-4.1 librsvg2-common dpkg
./packaging/linux.sh
/usr/bin/python3 -B tests/linux_smoke.py
```

For the other desktop previews, set `JAVA_HOME` to a JDK 25 with JavaFX, including javafx.web, such as [Azul Zulu FX](https://www.azul.com/downloads/). The assembler uses MinGW-w64 and ImageMagick on Linux.

```sh
sudo apt install gcc-mingw-w64-x86-64 binutils-mingw-w64-x86-64 imagemagick
./packaging/java.sh
"$JAVA_HOME/bin/java" --enable-native-access=javafx.graphics,javafx.web,javafx.media \
  --add-modules javafx.controls,javafx.web -jar build/simple-browser.jar --smoke
python3 packaging/desktop.py
```

The generated packages are in `dist/`. The Linux test serves only a loopback page. The JavaFX test renders an in-memory HTML page.
