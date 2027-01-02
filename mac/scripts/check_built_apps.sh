#!/bin/sh
# Checks what the two built apps hold and declare, after build_app.sh built
# both into mac/build/. The owner's app must give no other program a way in,
# and hold no made-up data. Each check on the owner's app that looks for
# something TestKit brings is run on the trial app too, where it must find it,
# so a check that can never find anything fails.
#
#     mac/scripts/check_built_apps.sh

set -eu

mac="$(cd "$(dirname "$0")/.." && pwd)"
owner="$mac/build/Lamplighter.app"
trial="$mac/build/Lamplighter Trial.app"
failed=0

fail() {
    echo "check_built_apps: $1" >&2
    failed=1
}

for app in "$owner" "$trial"; do
    if [ ! -d "$app" ]; then
        echo "check_built_apps: $app is not built; run build_app.sh first." >&2
        exit 2
    fi
done

# Keys of Info.plist that would let another program open the app on something,
# or drive it: a URL scheme, a document type, a type of its own, scripting, an
# entry in the services menu, and an activity handed to macOS.
for key in CFBundleURLTypes CFBundleDocumentTypes UTExportedTypeDeclarations \
    UTImportedTypeDeclarations NSAppleScriptEnabled OSAScriptingDefinition \
    NSServices NSUserActivityTypes; do
    if /usr/libexec/PlistBuddy -c "Print :$key" "$owner/Contents/Info.plist" \
        >/dev/null 2>&1; then
        fail "the owner's app declares $key."
    fi
done

# `lamplighter service update` tells by this commit whether the app is old.
revision="$(/usr/libexec/PlistBuddy -c "Print :LamplighterRevision" \
    "$owner/Contents/Info.plist" 2>/dev/null || true)"
if [ "$revision" != "$(git -C "$mac" rev-parse HEAD)" ]; then
    fail "the owner's app says it was built from \"$revision\", not this commit."
fi

# Shortcuts actions are written into this folder when an app has any.
if [ -e "$owner/Contents/Resources/Metadata.appintents" ]; then
    fail "the owner's app has Shortcuts actions."
fi

# The app's icon, and the small apps' inside it, which macOS shows when it asks
# the owner for a right. Without the name macOS draws a blank icon.
for app in "$owner" "$owner/Contents/Helpers/"*.app; do
    icon="$(/usr/libexec/PlistBuddy -c "Print :CFBundleIconName" \
        "$app/Contents/Info.plist" 2>/dev/null || true)"
    if [ "$icon" != AppIcon ] || ! xcrun assetutil --info "$app/Contents/Resources/Assets.car" \
        2>/dev/null | grep -q '"Name" : "AppIcon"'; then
        fail "$(basename "$app") has no icon."
    fi
done

# The hardened runtime is on in both builds. The owner's app has one exception to
# it, without which a build with no team could not load the Sparkle inside it.
for app in "$owner" "$trial"; do
    if ! codesign -dv "$app" 2>&1 | grep -q 'flags=.*runtime'; then
        fail "$(basename "$app") is signed without the hardened runtime."
    fi
done
entitlements="$(codesign -d --entitlements - --xml "$owner" 2>/dev/null |
    grep -o '<key>[^<]*</key>' | sed 's/<[^>]*>//g' | tr '\n' ' ' || true)"
if [ "$entitlements" != "com.apple.security.cs.disable-library-validation " ]; then
    fail "the owner's app has other entitlements than its one: $entitlements"
fi

if ! make -C "$mac/.." mac-app-starts; then
    fail "the owner's app ends as it starts."
fi

# Two small apps lie inside the owner's app alone, each signed on its own, with
# the one entitlement it needs to be asked about and the words macOS asks with.
check_helper() {
    helper="Contents/Helpers/$1.app"
    if [ -e "$trial/$helper" ]; then
        fail "the trial app holds $1, which reaches what is really the owner's."
    fi
    if [ ! -d "$owner/$helper" ]; then
        fail "the owner's app does not hold $1."
        return
    fi
    if ! codesign -dv "$owner/$helper" 2>&1 | grep -q 'flags=.*runtime'; then
        fail "$1 is signed without the hardened runtime."
    fi
    may="$(codesign -d --entitlements - --xml "$owner/$helper" 2>/dev/null |
        grep -o '<key>[^<]*</key>' | sed 's/<[^>]*>//g' | tr '\n' ' ' || true)"
    if [ "$may" != "$2 " ]; then
        fail "$1 has other entitlements than its one: $may"
    fi
    if ! /usr/libexec/PlistBuddy -c "Print :$3" \
        "$owner/$helper/Contents/Info.plist" >/dev/null 2>&1; then
        fail "$1 does not say why it asks, so macOS refuses it."
    fi
}
check_helper "Lamplighter Reminders" com.apple.security.personal-information.calendars \
    NSRemindersFullAccessUsageDescription
check_helper "Lamplighter Pages" com.apple.security.automation.apple-events \
    NSAppleEventsUsageDescription
if ! codesign --verify --deep --strict "$owner"; then
    fail "the owner's app is not signed whole with the apps inside it."
fi

# TestKit's symbols, which hold its module's name. A build that links TestKit
# keeps them, so the trial app must show some.
symbols() {
    nm -a "$1/Contents/MacOS/$(basename "$1" .app)" 2>/dev/null | grep -c '7TestKit' || true
}
if [ "$(symbols "$owner")" -ne 0 ]; then
    fail "the owner's app holds symbols of TestKit."
fi
if [ "$(symbols "$trial")" -eq 0 ]; then
    fail "the trial app shows no symbol of TestKit, so this check finds nothing."
fi

# TestKit's marker text, read from its one place in the source.
marker="$(sed -n 's/^public let testKitMarker: StaticString = "\(.*\)"$/\1/p' \
    "$mac/Sources/TestKit/TestKit.swift")"
if [ -z "$marker" ]; then
    fail "TestKit's marker text was not found in its source."
fi
holds_marker() {
    LC_ALL=C grep -a -F -q -- "$marker" "$1/Contents/MacOS/$(basename "$1" .app)"
}
if [ -n "$marker" ] && holds_marker "$owner"; then
    fail "the owner's app holds TestKit's marker text."
fi
if [ -n "$marker" ] && ! holds_marker "$trial"; then
    fail "the trial app does not hold TestKit's marker text, so this check finds nothing."
fi

# No fixture file, and no part of TestKit as a file of its own. The tour's
# made-up app is the one such file the owner's app carries on purpose.
found="$(find "$owner" \( -name '*.json' -o -iname '*testkit*' \) \
    ! -path '*/Lamplighter_Screens.bundle/*/Tour/example.json' -print)"
if [ -n "$found" ]; then
    fail "the owner's app holds fixture or TestKit files: $found"
fi

if [ "$failed" -ne 0 ]; then
    exit 1
fi
echo "check_built_apps: both apps passed."
