#!/bin/bash
# Throwaway: finds what ends the test run early.
cd "$(dirname "$0")/.."
swift test --skip-build --no-parallel --filter rowsThatComeInAbove 2>&1 | grep -E "failed|passed"
for v in plain nr nowatch noscroller; do
  DIAG_VARIANT=$v swift test --skip-build --no-parallel --filter aSentMessageIsBroughtIntoViewFromAnywhere 2>&1 | grep -E "passed after|failed after|EXIT CALLED|Test run with|recorded an issue" | cut -c1-200
  echo "VARIANT $v EXIT ${PIPESTATUS[0]}"
done
