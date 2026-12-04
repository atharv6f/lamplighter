#!/bin/bash
set -eu
cd /app
printf '%s\n' 'The card service refused the charge at checkout: code PAY-4031, because the merchant account is suspended.' > answer.md
