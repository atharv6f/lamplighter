#!/bin/bash
# The reference runs no reader: it writes what the page gives.
set -eu
printf '%s\n' '42' > /app/answer.txt
