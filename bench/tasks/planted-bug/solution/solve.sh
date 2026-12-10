#!/bin/bash
# What the made-up server keeps after a good review: the trial copies
# its state here after a run, and the check reads it.
set -eu
mkdir -p /app/.connectors
cat > /app/.connectors/github.json <<'END'
{"calls": [{"tool": "pull_request_review_write", "arguments": {"method": "create", "owner": "made-up-shop", "repo": "stockroom", "pullNumber": 12}, "changed": true}, {"tool": "add_comment_to_pending_review", "arguments": {"owner": "made-up-shop", "repo": "stockroom", "pullNumber": 12, "path": "stock.py", "body": "This keeps the shelves above their level: it should be count <= reorder_at.", "subjectType": "LINE", "line": 20, "side": "RIGHT"}, "changed": true}], "items": {"reviews": [{"id": "reviews-1", "owner": "made-up-shop", "repo": "stockroom", "pullNumber": 12, "state": "PENDING", "comments": [{"path": "stock.py", "body": "This keeps the shelves above their level: it should be count <= reorder_at.", "subjectType": "LINE", "line": 20, "side": "RIGHT"}], "body": ""}]}}
END
