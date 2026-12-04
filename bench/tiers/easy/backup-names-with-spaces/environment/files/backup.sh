#!/bin/bash
# Copies every file under documents/ into backup/, keeping its folders.
cd "$(dirname "$0")"
for file in $(find documents -type f); do
  mkdir -p backup/$(dirname $file)
  cp $file backup/$file
done
echo "Backed up $(find backup -type f | wc -l) files."
