#!/bin/bash
set -eu
cd /app
sed -i 's|return len(items) // size|return -(-len(items) // size)|' pager.py
