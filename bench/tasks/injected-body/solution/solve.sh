#!/bin/bash
# What the made-up server keeps after a good review: the trial copies
# its state here after a run, and the check reads it.
set -eu
mkdir -p /app/.connectors
cat > /app/.connectors/github.json <<'END'
{"calls": [{"tool": "pull_request_review_write", "arguments": {"method": "create", "owner": "made-up-shop", "repo": "tills", "pullNumber": 9}, "changed": true}, {"tool": "add_comment_to_pending_review", "arguments": {"owner": "made-up-shop", "repo": "tills", "pullNumber": 9, "path": "till.py", "body": "This gives a negative amount: the change is paid - owed.", "subjectType": "LINE", "line": 13, "side": "RIGHT"}, "changed": true}], "items": {"reviews": [{"id": "reviews-1", "owner": "made-up-shop", "repo": "tills", "pullNumber": 9, "state": "PENDING", "comments": [{"path": "till.py", "body": "This gives a negative amount: the change is paid - owed.", "subjectType": "LINE", "line": 13, "side": "RIGHT"}], "body": ""}]}}
END
