#!/bin/bash
set -eu
cd /app
mkdir -p notes
printf '%s\n' 'Status: draft' '2026-07-08' '' 'files-02 took no writes from 14:10 to 15:25 because its disk was full. Nothing was lost.' > notes/2026-07-08-server-outage.md
