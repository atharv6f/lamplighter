#!/bin/sh
# Checks the app that `python -m scripts.pack` made, before anybody gets it:
# what it holds, and that its service starts with nothing of this Mac's but a
# new home folder. It runs on the Mac that packed it.
#
#     sh scripts/pack/check_packed.sh

set -eu

repository="$(cd "$(dirname "$0")/../.." && pwd)"
app="$repository/mac/build/installed/Lamplighter.app"
front="$app/Contents/Helpers/lamplighter"
plain="$app/Contents/Helpers/lamplighter-python"
info="$app/Contents/Info.plist"
failed=0

fail() {
    echo "check_packed: $1" >&2
    failed=1
}

if [ "$(/usr/libexec/PlistBuddy -c "Print :CFBundleIdentifier" "$info")" != \
    io.github.atharv6f.lamplighter ]; then
    fail "the app has the id of a build from a checkout."
fi
if /usr/libexec/PlistBuddy -c "Print :LamplighterCheckout" "$info" >/dev/null 2>&1; then
    fail "the app names the checkout it was built in."
fi
if [ "$(/usr/libexec/PlistBuddy -c "Print :CFBundleIconName" "$info")" != AppIcon ] \
    || [ ! -s "$app/Contents/Resources/Assets.car" ]; then
    fail "the app lost its icon."
fi
if ! grep -q "\"commit\": \"$(git -C "$repository" rev-parse HEAD)\"" \
    "$app/Contents/Resources/service/build.json"; then
    fail "the app was not made from this commit."
fi

# Neither program has an exception to the hardened runtime, or a right macOS
# would ask the owner about.
for program in "$app" "$front" "$plain"; do
    if codesign -d --entitlements - --xml "$program" 2>/dev/null | grep -q '<key>'; then
        fail "$(basename "$program") has entitlements."
    fi
done

# The app starts: macOS takes every library in it. This opens no window.
if ! "$app/Contents/MacOS/Lamplighter" --only-load; then
    fail "the app ends as it starts."
fi

# The two small apps keep the one right each needs, or macOS refuses them.
keeps() {
    if ! codesign -d --entitlements - --xml "$app/Contents/Helpers/$1" 2>/dev/null \
        | grep -q "$2"; then
        fail "$1 lost its right to $2."
    fi
}
keeps "Lamplighter Pages.app" com.apple.security.automation.apple-events
keeps "Lamplighter Reminders.app" com.apple.security.personal-information.calendars

# A path of this Mac would tell everybody who made the app, and where.
found="$(grep -r -l -F -- "$repository" "$app" | head -n 5 || true)"
if [ -n "$found" ]; then
    fail "these files name the folder the app was built in: $found"
fi

# The service, started as macOS starts it. Its home is new, so it finds nothing
# on this Mac that an owner's Mac may not have.
# The temporary folder is reached through a link, and the service takes none.
home="$(cd "$(mktemp -d)" && pwd -P)"
mkdir -p "$home/Library/Logs"
env -i HOME="$home" PATH=/usr/bin:/bin "$front" agent &
service=$!
works="$home/Library/Application Support/Lamplighter/accepted"
left=60
while [ ! -s "$works" ] && [ "$left" -gt 0 ] && kill -0 "$service" 2>/dev/null; do
    sleep 1
    left=$((left - 1))
done
if [ ! -s "$works" ]; then
    fail "the service did not start:"
    tail -n 30 "$home/Library/Logs/Lamplighter/"*.log >&2 || true
fi
kill "$service" 2>/dev/null || true
wait "$service" || fail "the service did not end well when it was asked to."
rm -rf "$home"

# Running it wrote nothing into it.
if ! codesign --verify --deep --strict "$app"; then
    fail "the app is not signed whole after it ran."
fi

if [ "$failed" -ne 0 ]; then
    exit 1
fi
echo "check_packed: the app passed."
