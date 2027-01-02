#!/bin/sh
# Builds one of the two apps as a release build and puts it in build/.
#
#     mac/scripts/build_app.sh Lamplighter         build/Lamplighter.app
#     mac/scripts/build_app.sh LamplighterTrial    build/Lamplighter Trial.app
#
# The Xcode project must exist: `make mac-project` makes it.
#
# The owner's app says which commit it was built from, and runs its commands
# from the checkout it was built in. `lamplighter service update` builds in a
# folder of its own for the checkout the app is used from, so it gives both,
# as APP_REVISION and APP_CHECKOUT. APP_ID and APP_NAME are those of the app
# it replaces, which a build would otherwise give itself.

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
checkout="${APP_CHECKOUT:-$(dirname "$mac")}"
revision="${APP_REVISION:-$(git -C "$mac" rev-parse HEAD)}"

xcodebuild \
    -project "$mac/Lamplighter.xcodeproj" \
    -scheme "$1" \
    -configuration Release \
    -derivedDataPath "$derived" \
    -quiet \
    LAMPLIGHTER_CHECKOUT="$checkout" \
    LAMPLIGHTER_REVISION="$revision" \
    ${APP_ID:+LAMPLIGHTER_ID="$APP_ID"} \
    ${APP_NAME:+LAMPLIGHTER_NAME="$APP_NAME"} \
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
