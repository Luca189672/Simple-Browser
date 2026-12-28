#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
mkdir -p build/classes dist
"$JAVA_HOME/bin/javac" --add-modules javafx.controls,javafx.web -encoding UTF-8 -d build/classes desktop/SimpleBrowser.java
cp assets/globe.png desktop/browser.css build/classes/
"$JAVA_HOME/bin/jar" --create --file build/simple-browser.jar --main-class SimpleBrowser -C build/classes .
