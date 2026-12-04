#!/bin/bash
set -eu
cd /app
rm tmp/*.log
echo cleaned >> tmp/state.txt
