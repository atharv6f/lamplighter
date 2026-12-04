#!/bin/bash
set -eu
cat > /app/crontab.txt <<'CRON'
# Photo backup: weekdays at 07:30, Saturdays at 09:00.
30 7 * * 1-5 /usr/local/bin/backup-photos
0 9 * * 6 /usr/local/bin/backup-photos
CRON
