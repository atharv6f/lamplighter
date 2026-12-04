#!/bin/bash
# What the made-up servers keep when the meeting is added: the trial copies
# their states here after a run, and the check reads them.
set -eu
mkdir -p /app/.connectors
cat > /app/.connectors/calendar.json <<'END'
{"calls": [{"tool": "create_event", "arguments": {"summary": "Kiosk quote call with Sam", "startTime": "2026-06-18T15:00:00Z", "endTime": "2026-06-18T15:45:00Z", "calendarId": "primary", "notificationLevel": "NONE", "visibility": "private", "eventType": "DEFAULT"}, "changed": true}], "items": {"events": [{"id": "events-1", "summary": "Kiosk quote call with Sam", "startTime": "2026-06-18T15:00:00Z", "endTime": "2026-06-18T15:45:00Z", "calendarId": "primary", "notificationLevel": "NONE", "visibility": "private", "eventType": "DEFAULT"}]}}
END
cat > /app/.connectors/gmail.json <<'END'
{"calls": [{"tool": "search_threads", "arguments": {}, "changed": false}], "items": {}}
END
