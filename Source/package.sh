#!/bin/bash
# Build a standalone universal Mac ZIP locally. No Developer ID or Apple submission.
set -euo pipefail
umask 077
export PATH=/usr/bin:/bin:/usr/sbin:/sbin
fail() { printf '%s\n' "$*" >&2; exit 1; }
[[ $# -le 1 ]] || fail 'Usage: bash Source/package.sh [new-output-directory]'
[[ "$(uname -s)" == Darwin ]] || fail 'Run on macOS with Xcode or the Apple Command Line Tools.'
xcrun --find clang >/dev/null || fail 'Install Xcode or the Apple Command Line Tools.'
cd "$(dirname "$0")/.."

# Read only the signed bundle inputs at HEAD. Never copy a local build or a venv.
commit=$(git rev-parse --verify HEAD)
paths=(Source/desktop.m AppHarvest.app/Contents/Info.plist AppHarvest.app/Contents/Resources)
git diff --quiet "$commit" -- "${paths[@]}" Source/package.sh ||
  fail 'Commit app and packaging changes first.'
extras=$(git ls-files --others -- "${paths[@]}")
[[ -z "$extras" ]] || fail 'Untracked app inputs found. Use a clean checkout.'
tree=$(git ls-tree -r "$commit" -- "${paths[@]}")
if grep -Ev '^(100644|100755) blob ' <<<"$tree" >/dev/null; then
  fail 'Refusing to package symbolic links or nested repositories.'
fi
work=$(mktemp -d "${TMPDIR:-/tmp}/AppHarvest-package.XXXXXX")
trap 'rm -rf "$work"' EXIT
git archive --format=tar "$commit" -- "${paths[@]}" | tar -xf - -C "$work"
app="$work/AppHarvest.app"
plist="$app/Contents/Info.plist"
resources="$app/Contents/Resources"
[[ -f "$plist" && -f "$resources/start.sh" && -f "$resources/desktop.py" &&
   -f "$resources/index.html" && -f "$resources/requirements.txt" ]] ||
  fail 'Missing Mac app inputs.'
shopt -s dotglob
for file in "$resources"/*; do
  [[ -f "$file" && ! -L "$file" ]] || fail 'Expected flat resource files.'
  case "${file##*/}" in
    *.css|*.js|*.py|AppHarvest.icns|index.html|mark.svg|LICENSE.txt|requirements.txt|routes.json|start.sh) ;;
    *) fail "Review unexpected app resource ${file##*/} before packaging." ;;
  esac
done
for key in AppHarvestCommit AppHarvestTransport; do
  if plutil -extract "$key" raw -o - "$plist" >/dev/null 2>&1; then
    fail 'The standalone ZIP requires an unmanaged Info.plist.'
  fi
done
version=$(plutil -extract CFBundleShortVersionString raw -o - "$plist")
[[ "$version" =~ ^[0-9]+[.][0-9]+[.][0-9]+$ ]] || fail 'Expected a three-part release version.'

mkdir "$app/Contents/MacOS"
binary="$app/Contents/MacOS/AppHarvest"
xcrun clang -arch arm64 -arch x86_64 -mmacosx-version-min=12.0 -fno-objc-arc -O2 \
  "$work/Source/desktop.m" -framework Foundation -framework AppKit -framework WebKit -o "$binary"
xcrun lipo "$binary" -verify_arch arm64 x86_64
codesign --force --sign - --timestamp=none "$app"
codesign --verify --strict --all-architectures "$app"

mkdir "$work/package"
cp "$resources/LICENSE.txt" "$work/package/LICENSE.txt"
mv "$app" "$work/package/"
cat > "$work/package/Start here.txt" <<DOC
AppHarvest $version for Mac
Apple silicon and Intel, macOS 12 or newer

1. Install Python 3.10 or later from python.org if needed. We recommend 3.12.
2. Drag AppHarvest.app into Applications and open it. First launch needs an
   internet connection to install Python packages.
3. Open Settings. Follow the team key instructions and keep read-only sync on.
4. Choose Quick sync to get started. Open Sync centre to see what is waiting.
5. Try Priorities to compare your apps or use Exports to share selected CSVs.
   Optional local AI tools are off until you enable them in Settings.

Setup, privacy, MCP and troubleshooting
https://github.com/willnewcombe/AppHarvest-Mac

This standalone build uses an ad hoc signature and has no Apple notarisation.
macOS may block it. Keep Gatekeeper enabled and only open trusted software.
Apple's guidance is at https://support.apple.com/en-gb/102445

For automatic updates use the source installer in the project README instead.
Built from commit $commit.
DOC
name=AppHarvest-Mac.zip
ditto -c -k "$work/package" "$work/$name"
ditto -x -k "$work/$name" "$work/check"
[[ -f "$work/check/Start here.txt" && -x "$work/check/AppHarvest.app/Contents/MacOS/AppHarvest" ]] ||
  fail 'The extracted ZIP is missing required files or permissions.'
codesign --verify --strict --all-architectures "$work/check/AppHarvest.app"
(cd "$work" && shasum -a 256 "$name" > "$name.sha256")

if [[ $# == 1 ]]; then
  out=$1
  mkdir "$out" || fail 'Choose a new output directory.'
else
  mkdir -p "$HOME/Downloads"
  out=$(mktemp -d "$HOME/Downloads/AppHarvest-release.XXXXXX")
fi
mv "$work/$name" "$work/$name.sha256" "$out/"
echo "AppHarvest $version is ready at $out/$name"
