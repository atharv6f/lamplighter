#!/bin/bash
set -eu
cd /app
mkdir -p notes
printf '%s\n' 'Status: draft' '2026-06-19' '' 'Window cleaners come at 07:00 on 19 June. Close the blinds and clear the sills before you leave on Thursday.' > notes/2026-06-19-window-cleaning.md
