#!/bin/bash
set -eu
cd /app
mkdir -p notes
printf '%s\n' 'Status: draft' '2026-06-01' '' 'From 1 June, claim expenses with the form at forms.example/expenses. Paper claims are no longer paid.' > notes/2026-06-01-expense-form.md
