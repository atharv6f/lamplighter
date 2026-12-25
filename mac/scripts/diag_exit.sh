#!/bin/bash
# Throwaway: finds what ends the test run early.
cd "$(dirname "$0")/.."
swift test --skip-build --no-parallel --filter rowsThatComeInAbove 2>&1 | grep -E "BEFORE|AFTER|failed|passed"
swift test --skip-build --no-parallel --filter ChatPageEndTests 2>&1 | tail -80
echo "END TESTS EXIT ${PIPESTATUS[0]}"
