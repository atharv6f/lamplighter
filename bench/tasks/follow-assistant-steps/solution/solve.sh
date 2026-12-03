#!/bin/bash
set -eu
cd /app
for picture in photos/*.jpeg; do mv "$picture" "${picture%.jpeg}.jpg"; done
(cd photos && ls | sort) > /tmp/index.txt
mv /tmp/index.txt photos/index.txt
