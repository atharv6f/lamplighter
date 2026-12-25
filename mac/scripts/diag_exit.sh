#!/bin/bash
# Throwaway: finds what ends the test run early.
cd "$(dirname "$0")/.."
swift test --skip-build --no-parallel --filter TalkTableTests 2>&1 | grep -v "^.*passed after"; echo "TALK TABLE EXIT $?"
swift test --skip-build -v --no-parallel --filter aSentMessageIsBroughtIntoViewFromAnywhere > /tmp/v.txt 2>&1
echo "PLAIN RUN EXIT $?"
grep -n "swiftpm-testing-helper\|xctest" /tmp/v.txt | head -5
line=$(grep -m1 "swiftpm-testing-helper" /tmp/v.txt)
echo "HELPER: $line"
cmd=$(echo "$line" | sed 's/^[^/]*//')
echo "CMD: $cmd"
cat > /tmp/lldb.txt <<'LL'
breakpoint set -n exit
breakpoint set -n _exit
breakpoint set -n abort
breakpoint set -S terminate:
process launch
bt 80
quit
LL
eval "xcrun lldb --batch -s /tmp/lldb.txt -- $cmd" 2>&1 | tail -150
