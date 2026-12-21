#!/bin/bash
set -eu
cd "$(dirname "$0")"
trap 'echo; read -r -p "Press Return to close. " reply || true' EXIT
if ! /usr/bin/xcrun -f clang &>/dev/null; then
  echo "This optional rebuild requires Xcode or the Apple Command Line Tools."
  exit 1
fi
out="$(mktemp -d "$HOME/Downloads/AppHarvest-build.XXXXXX")/AppHarvest.app"
mkdir -p "$out/Contents/MacOS"
cp AppHarvest.app/Contents/Info.plist "$out/Contents/"
cp -R AppHarvest.app/Contents/Resources "$out/Contents/"
/usr/bin/xcrun clang -mmacosx-version-min=12.0 -fno-objc-arc -O2 Source/desktop.m -framework Foundation -framework AppKit -framework WebKit -o "$out/Contents/MacOS/AppHarvest"
/usr/bin/codesign --sign - --force "$out"
/usr/bin/codesign --verify --strict "$out"
echo "Local build ready at $out"
/usr/bin/open -R "$out"
