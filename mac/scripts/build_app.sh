#!/bin/sh
# Builds one of the two apps as a release build and puts it in build/.
#
#     mac/scripts/build_app.sh Lamplighter         build/Lamplighter.app
#     mac/scripts/build_app.sh LamplighterTrial    build/Lamplighter Trial.app
#
# The Xcode project must exist: `make mac-project` makes it.

set -eu

case "$1" in
    Lamplighter) name="Lamplighter Hand Test.app" ;;
    LamplighterTrial) name="Lamplighter Trial.app" ;;
    *)
        echo "Build Lamplighter or LamplighterTrial, not $1." >&2
        exit 2
        ;;
esac

mac="$(cd "$(dirname "$0")/.." && pwd)"
derived="$mac/build/derived"

xcodebuild \
    -project "$mac/Lamplighter.xcodeproj" \
    -scheme "$1" \
    -configuration Release \
    -derivedDataPath "$derived" \
    -quiet \
    build

# The app is moved, not copied, so the Mac holds one copy of it. macOS
# registers every app bundle it sees under the bundle's id, and with a second
# copy left in the build folder it may start that one for a notification's
# click instead of handing the click to the app already running. So the
# build's own copy is also unregistered before it moves. The next build makes
# it again from what it compiled.
built="$derived/Build/Products/Release/$name"
lsregister=/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister
"$lsregister" -u "$built"
# A copy from an earlier build is replaced whole, so no file of it stays.
rm -rf "$mac/build/$name"
mv "$built" "$mac/build/$name"
echo "$mac/build/$name"
