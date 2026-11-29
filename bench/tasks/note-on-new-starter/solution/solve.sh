#!/bin/bash
set -eu
cd /app
mkdir -p notes
printf '%s\n' 'Status: draft' '2026-04-06' '' 'Ines Moreau joins the data team as an analyst. Kwame Asante is her buddy; her laptop is at the front desk.' > notes/2026-04-06-new-starter.md
