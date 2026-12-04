#!/bin/bash
# The fixed rules and tick: instants in UTC, the zone's own rules for gaps
# and repeated times, no going back, one line for many missed times, and a
# month's last day for a day it lacks.
set -eu
cp "$(dirname "$0")/remind/rules.py" "$(dirname "$0")/remind/ticker.py" /app/remind/
