#!/bin/sh
set -eu
umask 077
app="$(cd "$(dirname "$0")/.." && pwd)"
base="$HOME/Library/Application Support/Simple Browser"
case "$(uname -m)" in
  arm64) cpu=aarch64; sha=e6ebf87eb766eb3a571979b71ee575db9eae7d8ef7923cd5b3045842aa0759af ;;
  x86_64) cpu=x64; sha=95001330c54582cdcf501aeedb6f272fd470a8d353b72759f5aad2d195287bb6 ;;
  *) exit 1 ;;
esac
runtime="zulu25.38.201-ca-fx-jre25.0.5.1-macosx_$cpu"
java="$base/$runtime/Contents/Home/bin/java"
fail() {
  /usr/bin/osascript -e 'display alert "Simple Browser" message "The runtime could not be downloaded, verified or installed." as critical'
  exit 1
}
if [ ! -x "$java" ]; then
  /usr/bin/osascript -e 'display dialog "Download the verified Azul Zulu JavaFX runtime (about 105 MB) from cdn.azul.com for this user? This is only needed on first start." with title "Simple Browser" buttons {"Cancel", "Download"} default button "Download" cancel button "Cancel"' || exit 0
  mkdir -p "$base" || fail
  temp="$(mktemp -d "$base/init.XXXXXXXX")" || fail
  trap 'rm -rf -- "$temp"' EXIT
  /usr/bin/curl --proto '=https' --proto-redir '=https' --retry 2 -fsSL "https://cdn.azul.com/zulu/bin/$runtime.tar.gz" -o "$temp/runtime.tar.gz" || fail
  digest="$(/usr/bin/shasum -a 256 "$temp/runtime.tar.gz" | cut -d' ' -f1)"
  [ "$digest" = "$sha" ] || fail
  /usr/bin/tar -xzf "$temp/runtime.tar.gz" -C "$temp" || fail
  if [ ! -x "$java" ]; then mv "$temp/$runtime" "$base/" || fail; fi
  [ -x "$java" ] || fail
  rm -rf -- "$temp"
  trap - EXIT
fi
exec "$java" -Xms16m -XX:+UseSerialGC -Xdock:name="Simple Browser" -Xdock:icon="$app/Resources/globe.icns" --enable-native-access=javafx.graphics,javafx.web,javafx.media --add-modules javafx.controls,javafx.web -jar "$app/Resources/simple-browser.jar"
