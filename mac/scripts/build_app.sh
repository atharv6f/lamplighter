#!/bin/sh
# Builds one of the two apps as a release build and puts it in build/.
#
#     mac/scripts/build_app.sh Lamplighter         build/Lamplighter.app
#     mac/scripts/build_app.sh LamplighterTrial    build/Lamplighter Trial.app
#
# The Xcode project must exist: `make mac-project` makes it.

set -eu

case "$1" in
    Lamplighter) name="Lamplighter.app" ;;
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

# A copy from an earlier build is replaced whole, so no file of it stays.
rm -rf "$mac/build/$name"
cp -R "$derived/Build/Products/Release/$name" "$mac/build/$name"
echo "$mac/build/$name"
