#!/bin/bash
set -eu
cd /app
sed -i 's/quantity + unit_cents/quantity * unit_cents/' prices.py
