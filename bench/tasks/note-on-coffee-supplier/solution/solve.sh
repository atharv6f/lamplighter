#!/bin/bash
set -eu
cd /app
mkdir -p notes
printf '%s\n' 'Status: draft' '2026-06-01' '' 'Coffee now comes from Bramble Roasters. The order is BR-5521; quote it if a bag is missing.' > notes/2026-06-01-coffee-supplier.md
