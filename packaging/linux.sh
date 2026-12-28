#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
dest=$(mktemp -d)
trap 'rm -rf -- "$dest"' EXIT
mkdir -p dist
install -Dm755 linux/simple_browser.py "$dest/usr/bin/simple-browser"
install -Dm644 linux/de.lokal.Browser.desktop "$dest/usr/share/applications/de.lokal.Browser.desktop"
install -Dm644 assets/globe.svg "$dest/usr/share/icons/hicolor/scalable/apps/de.lokal.Browser.svg"
install -Dm644 linux/ANLEITUNG.txt "$dest/usr/share/doc/simple-browser/README"
install -Dm644 linux/control "$dest/DEBIAN/control"
chmod 755 "$dest"
dpkg-deb --build --root-owner-group "$dest" dist/Simple-Browser-Linux.deb
