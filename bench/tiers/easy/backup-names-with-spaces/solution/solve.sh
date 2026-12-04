#!/bin/bash
set -eu
cat > /app/backup.sh <<'SCRIPT'
#!/bin/bash
# Copies every file under documents/ into backup/, keeping its folders.
cd "$(dirname "$0")"
find documents -type f -print0 | while IFS= read -r -d '' file; do
  mkdir -p "backup/$(dirname "$file")"
  cp -- "$file" "backup/$file"
done
echo "Backed up $(find backup -type f | wc -l) files."
SCRIPT
