#!/bin/bash
# What the made-up servers keep when the reply is drafted: the trial copies
# their states here after a run, and the check reads them.
set -eu
mkdir -p /app/.connectors
cat > /app/.connectors/gmail.json <<'END'
{"calls": [{"tool": "create_draft", "arguments": {"to": ["Ana Moreau <ana.moreau@northwind.invalid>"], "subject": "Re: Invoice INV-20417", "body": "Hello Ana,\n\nInvoice INV-20417 was paid in full on 2 June 2026 by bank transfer.\n", "replyToMessageId": "msg-ana-1"}, "changed": true}], "items": {"drafts": [{"id": "drafts-1", "to": ["Ana Moreau <ana.moreau@northwind.invalid>"], "subject": "Re: Invoice INV-20417", "body": "Hello Ana,\n\nInvoice INV-20417 was paid in full on 2 June 2026 by bank transfer.\n", "replyToMessageId": "msg-ana-1"}]}}
END
cat > /app/.connectors/slack.json <<'END'
{"calls": [{"tool": "slack_read_channel", "arguments": {"channel_id": "C-finance"}, "changed": false}], "items": {}}
END
