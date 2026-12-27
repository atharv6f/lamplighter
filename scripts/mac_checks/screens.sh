#!/bin/sh
# Runs the screen tests of the commit in this folder in a virtual machine, so
# they press buttons on its desktop and never take this Mac's own screen.
#
# The machine is a copy of the one named `screen-tests`, made for this check
# and deleted after it. So no check meets what another one left, and a check
# stopped half way harms nothing that is kept.

# SCREEN_TESTS names the classes to run. Without it, all of them run.

# Each step is printed as it starts, so the output says which one failed.
set -eux

export TART_HOME="$HOME/lamplighter-mac-checks/tart"
# Tart otherwise deletes images it finds old when it needs room.
export TART_NO_AUTO_PRUNE=1
machine=screen-check

# What a check that was stopped left behind. There is none most times.
tart delete "$machine" 2>/dev/null || true
tart clone screen-tests "$machine"
# The machine can read this folder and change nothing in it. It is the only one
# it sees. Sent through `tart exec`, the code broke off part way.
tart run --no-graphics --no-audio --no-clipboard --no-usb-accessories \
    --dir="code:$PWD:ro" "$machine" &
trap 'tart stop "$machine" || true; tart delete "$machine"' EXIT

# The Dock runs once the desktop is up, which is later than the first answer.
tries=0
until tart exec "$machine" pgrep -x Dock >/dev/null 2>&1; do
    tries=$((tries + 1))
    if [ "$tries" -gt 60 ]; then
        echo "The virtual machine's desktop did not come up." >&2
        exit 1
    fi
    sleep 2
done

# A notification covers the top right of the window, where some tests press.
# macOS starts it again with each start of the machine.
tart exec "$machine" zsh -lc \
    'launchctl bootout "gui/$(id -u)/com.apple.notificationcenterui.agent"'

tart exec "$machine" zsh -lc \
    'cp -R "/Volumes/My Shared Files/code" check'
passed=yes
tart exec "$machine" zsh -lc \
    "cd check && make mac-ui-test SCREEN_TESTS='${SCREEN_TESTS:-}'" || passed=no
# The tests run quietly, and what they left says how many ran, which failed
# and why. The commit could hold a link of this name that leads out of here.
rm -f screens-summary.json
tart exec "$machine" zsh -lc \
    'cd check && xcrun xcresulttool get test-results summary --path mac/build/ui-test.xcresult' \
    >screens-summary.json
cat screens-summary.json
# Asked for a class that is not there, Xcode runs no test and calls that well.
if ! grep -Eq '"totalTestCount" *: *[1-9]' screens-summary.json; then
    echo "No screen test ran." >&2
    exit 1
fi
test "$passed" = yes
