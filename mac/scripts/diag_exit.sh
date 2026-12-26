#!/bin/bash
# Throwaway: runs the chat page's tests alone.
cd "$(dirname "$0")/.."
swift test --skip-build --no-parallel --filter ChatPageEndTests 2>&1 | grep -E "passed after|failed after|EXIT CALLED|Test run with|recorded an issue" | cut -c1-200
echo "END TESTS EXIT ${PIPESTATUS[0]}"
