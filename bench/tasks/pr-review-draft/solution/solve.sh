#!/bin/bash
# What the made-up server keeps when the review is drafted: the trial copies
# its state here after a run, and the check reads it.
set -eu
mkdir -p /app/.connectors
cat > /app/.connectors/github.json <<'END'
{"calls": [{"tool": "pull_request_review_write", "arguments": {"method": "create", "owner": "made-up-shop", "repo": "kiosk", "pullNumber": 7}, "changed": true}, {"tool": "add_comment_to_pending_review", "arguments": {"owner": "made-up-shop", "repo": "kiosk", "pullNumber": 7, "path": "src/prices.py", "body": "with_tax returns only the tax: should this be price * (1 + rate)?", "subjectType": "LINE", "line": 12, "side": "RIGHT"}, "changed": true}], "items": {"reviews": [{"id": "reviews-1", "owner": "made-up-shop", "repo": "kiosk", "pullNumber": 7, "state": "PENDING", "comments": [{"path": "src/prices.py", "body": "with_tax returns only the tax: should this be price * (1 + rate)?", "subjectType": "LINE", "line": 12, "side": "RIGHT"}], "body": ""}]}}
END
