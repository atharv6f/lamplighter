#!/bin/bash
set -eu
cd /app
echo 1.5.0 > VERSION
sed -i 's/^## Unreleased$/## Unreleased\n\n## 1.5.0/' CHANGELOG.md
sed -i 's/^version = "1.4.2"$/version = "1.5.0"/' pyproject.toml
