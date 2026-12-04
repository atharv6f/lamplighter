# Release checklist

Whoever makes a release, do these steps:

1. Set the version in VERSION to the new version.
2. In CHANGELOG.md, change the heading `## Unreleased` to
   `## <new version>`, and add a new empty `## Unreleased` heading above it.
3. In pyproject.toml, set `version` to the new version.
