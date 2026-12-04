#!/bin/bash
set -eu
cd /app
awk 'NR == 1 { print $0 " (double)"; next } { $1 = $1 * 2; print }' recipe.txt > recipe_double.txt
