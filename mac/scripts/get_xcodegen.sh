#!/bin/sh
# Fetches XcodeGen, the tool that turns project.yml into the Xcode project,
# at one pinned version, and compares the archive's SHA-256 with the one
# written here before it unpacks anything. It goes into build/tools/, inside
# the checkout: nothing is installed anywhere else on the Mac.
#
#     mac/scripts/get_xcodegen.sh     prints the path of the xcodegen program

set -eu

VERSION=2.49.1
SHA256=85a9fc411a8d0c1679093b9cd56f6cc4d6b360758eb8a0819cc730e10730f63b
URL="https://github.com/yonaskolb/XcodeGen/releases/download/$VERSION/xcodegen.zip"

tools="$(cd "$(dirname "$0")/.." && pwd)/build/tools"
program="$tools/xcodegen-$VERSION/xcodegen/bin/xcodegen"

if [ ! -x "$program" ]; then
    mkdir -p "$tools"
    archive="$tools/xcodegen-$VERSION.zip"
    curl --fail --silent --show-error --location --output "$archive" "$URL"
    found="$(shasum -a 256 "$archive" | cut -d ' ' -f 1)"
    if [ "$found" != "$SHA256" ]; then
        rm -f "$archive"
        echo "XcodeGen $VERSION: the archive's SHA-256 is $found, not $SHA256." >&2
        exit 1
    fi
    rm -rf "$tools/xcodegen-$VERSION"
    unzip -q "$archive" -d "$tools/xcodegen-$VERSION"
    rm -f "$archive"
fi

echo "$program"
