#!/bin/sh
# Runs the screen tests of the commit in this folder in a virtual machine, so
# they press buttons on its desktop and never take this Mac's own screen.
#
# The machine is a copy of the one named `screen-tests`, made for this check
# and deleted after it. So no check meets what another one left, and a check
# stopped half way harms nothing that is kept.

set -eu

export TART_HOME="$HOME/lamplighter-mac-checks/tart"
# Tart otherwise deletes images it finds old when it needs room.
export TART_NO_AUTO_PRUNE=1
machine=screen-check

# What a check that was stopped left behind. There is none most times.
tart delete "$machine" 2>/dev/null || true
tart clone screen-tests "$machine"
tart run --no-graphics --no-audio --no-clipboard --no-usb-accessories "$machine" &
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

git archive --format=tar HEAD |
    tart exec -i "$machine" zsh -lc 'mkdir check && tar -xf - -C check'
if ! tart exec "$machine" zsh -lc 'cd check && make mac-ui-test'; then
    # The tests run quietly, and what they left says which failed and why.
    tart exec "$machine" zsh -lc \
        'cd check && xcrun xcresulttool get test-results tests --path mac/build/ui-test.xcresult'
    exit 1
fi
