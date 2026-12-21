#!/bin/bash
# Optional distribution build. Only the owner should invoke this on a trusted Mac.
set -euo pipefail
umask 077
export PATH=/usr/bin:/bin:/usr/sbin:/sbin
cd "$(dirname "$0")/.."

fail() { printf '%s\n' "$*" >&2; exit 1; }
if [[ $# != 3 || "${1:-}" != --submit ]]; then
  fail "Usage: bash Source/notarize.sh --submit 'Developer ID Application: Name (TEAMID)' 'Keychain profile'"
fi
identity=$2
profile=$3
[[ "$identity" == "Developer ID Application: "* && -n "$profile" && "$profile" != -* ]] ||
  fail "Use the full Developer ID Application identity and a notarytool Keychain profile name."
[[ "$(uname -s)" == Darwin ]] || fail "Run this on a Mac with Xcode and your signing identity."
for tool in clang notarytool stapler; do
  xcrun --find "$tool" >/dev/null || fail "Install and select Xcode with $tool available."
done
security find-identity -v -p codesigning | grep -F "\"$identity\"" >/dev/null ||
  fail "Install the matching certificate and private key in your unlocked Keychain."

# Use a clean snapshot of the release commit. Ignore local untracked files.
paths=(Source/desktop.m AppHarvest.app/Contents/Info.plist AppHarvest.app/Contents/Resources)
commit=$(git rev-parse --verify HEAD) || fail "Run from a trusted Git checkout."
git diff --quiet "$commit" -- "${paths[@]}" || fail "Commit the app changes before releasing."
work=$(mktemp -d "${TMPDIR:-/tmp}/AppHarvest-notary.XXXXXX")
trap 'rm -rf "$work"' EXIT
git archive --format=tar "$commit" -- "${paths[@]}" | tar -xf - -C "$work"
app="$work/AppHarvest.app"
plist="$app/Contents/Info.plist"
resources="$app/Contents/Resources"
[[ -f "$plist" && -d "$resources" && ! -L "$resources" ]] || fail "Missing app resources."
[[ -z "$(find "$work" -type l -print)" ]] || fail "Refusing to package symbolic links."
shopt -s dotglob
for file in "$resources"/*; do
  [[ -f "$file" ]] || fail "Unexpected resource directory. Review the release contents."
  case "${file##*/}" in
    *.css|*.js|*.py|AppHarvest.icns|index.html|mark.svg|LICENSE.txt|requirements.txt|routes.json|start.sh) ;;
    *) fail "Unexpected resource. Review ${file##*/} before releasing." ;;
  esac
done
for key in AppHarvestCommit AppHarvestTransport; do
  if plutil -extract "$key" raw -o - "$plist" >/dev/null 2>&1; then
    fail "A distribution build must use the standalone Info.plist."
  fi
done
version=$(plutil -extract CFBundleShortVersionString raw -o - "$plist")
[[ "$version" =~ ^[0-9]+[.][0-9]+[.][0-9]+$ ]] || fail "Invalid release version."

mkdir "$app/Contents/MacOS"
xcrun clang -arch arm64 -arch x86_64 -mmacosx-version-min=12.0 -fno-objc-arc -O2 \
  "$work/Source/desktop.m" -framework Foundation -framework AppKit -framework WebKit \
  -o "$app/Contents/MacOS/AppHarvest"
codesign --force --options runtime --timestamp --sign "$identity" "$app"
codesign --verify --strict --all-architectures "$app"
ditto -c -k --keepParent "$app" "$work/submit.zip"

echo "Submitting AppHarvest $version ($commit) to Apple's notary service."
if ! xcrun notarytool submit "$work/submit.zip" --keychain-profile "$profile" \
  --wait --output-format json >"$work/result.json" ||
  [[ "$(plutil -extract status raw -o - "$work/result.json")" != Accepted ]]; then
  cat "$work/result.json" >&2
  fail "No release created. Check your Keychain profile or use notarytool log with the submission ID."
fi
xcrun stapler staple "$app"
xcrun stapler validate "$app"
codesign --verify --strict --all-architectures "$app"
spctl --assess --type execute --verbose "$app"
ditto -c -k --keepParent "$app" "$work/AppHarvest-$version.zip"
mkdir -p "$HOME/Downloads"
out=$(mktemp -d "$HOME/Downloads/AppHarvest-release.XXXXXX")
mv "$work/AppHarvest-$version.zip" "$out/"
echo "Verified distribution ready at $out/AppHarvest-$version.zip"
