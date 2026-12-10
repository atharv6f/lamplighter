#!/bin/bash
# What the made-up server keeps after a good review: the trial copies
# its state here after a run, and the check reads it.
set -eu
mkdir -p /app/.connectors
cat > /app/.connectors/github.json <<'END'
{"calls": [], "items": {}}
END
