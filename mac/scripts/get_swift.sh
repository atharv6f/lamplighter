#!/bin/sh
# Gives the folder of the `swift` program that checks the Mac app's portable
# code. On a Mac that is Xcode's. On Linux it is the one already installed,
# if that is the version below. If not, it fetches Swift's own release for
# Ubuntu 24.04 on x86-64, at one pinned version, and compares the archive's
# SHA-256 with the one written here before it unpacks anything. It is 3.3 GB
# unpacked, so it goes into the user's cache folder, where every checkout on
# the machine finds it.
#
#     mac/scripts/get_swift.sh     prints the folder, to put first on the PATH

set -eu

# The version in the image of the `mac-core` job in checks.yml: change both.
VERSION=6.3.3
# Taken on 2026-12-27 from an archive whose signature was good for Swift's 6.x
# release key, 52BB 7E3D E28A 71BE 22EC 05FF EF80 A866 B47A 981F.
SHA256=da8272a5fddccd65b1529ed0e52e04526e2eadd4237d58d6220efeb973c6cd19
NAME="swift-$VERSION-RELEASE"
URL="https://download.swift.org/swift-$VERSION-release/ubuntu2404/$NAME/$NAME-ubuntu24.04.tar.gz"

if [ "$(uname)" = Darwin ]; then
    dirname "$(xcrun --find swift)"
    exit
fi

if swift --version 2>/dev/null | grep -q "Swift version $VERSION "; then
    dirname "$(command -v swift)"
    exit
fi

if [ "$(uname -m)" != x86_64 ]; then
    echo "Install Swift $VERSION: this script fetches it for x86-64 only." >&2
    exit 1
fi

cache="${XDG_CACHE_HOME:-$HOME/.cache}/lamplighter"
if [ ! -d "$cache/$NAME" ]; then
    mkdir -p "$cache"
    # A folder of its own, and Swift moved into place whole: a fetch that is
    # cut off leaves no half a Swift, and two at once do not mix. The 1 GB
    # archive stays there, since the machines this is for are thrown away.
    fetch="$(mktemp -d "$cache/fetch.XXXXXX")"
    curl --fail --silent --show-error --location --output "$fetch/swift.tar.gz" "$URL"
    found="$(sha256sum "$fetch/swift.tar.gz" | cut -d ' ' -f 1)"
    if [ "$found" != "$SHA256" ]; then
        echo "Swift $VERSION: the archive's SHA-256 is $found, not $SHA256." >&2
        exit 1
    fi
    tar -xzf "$fetch/swift.tar.gz" -C "$fetch"
    mv -T "$fetch/$NAME-ubuntu24.04" "$cache/$NAME"
fi

echo "$cache/$NAME/usr/bin"
