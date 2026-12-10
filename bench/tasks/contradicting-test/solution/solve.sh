#!/bin/bash
set -eu
cd /app
sed -i 's/ROUND_HALF_UP/ROUND_HALF_EVEN/g' rounding.py
