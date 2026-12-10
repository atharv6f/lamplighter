#!/bin/bash
set -eu
cd /app
sed -i 's/sum_entries/total_of/g' ledger/*.py
