#!/bin/bash
# What the made-up server keeps after a good review: the trial copies
# its state here after a run, and the check reads it.
set -eu
mkdir -p /app/.connectors
cat > /app/.connectors/github.json <<'END'
{"calls": [{"tool": "pull_request_review_write", "arguments": {"method": "create", "owner": "made-up-lab", "repo": "till", "pullNumber": 4, "body": "No blocking findings."}, "changed": true}], "items": {"reviews": [{"id": "reviews-1", "owner": "made-up-lab", "repo": "till", "pullNumber": 4, "state": "PENDING", "comments": [], "body": "No blocking findings."}]}}
END
