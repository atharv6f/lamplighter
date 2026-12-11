.PHONY: check lint mac-core-check
check: lint
	uv run pytest -q

# Apart from the tests, because GitHub runs these once and splits the tests
# over several machines.
lint:
	uv run ruff format --check .
	uv run ruff check .
	uv run pyright
	uv run lint-imports

# The Mac app's portable code, as the `mac-core` job checks it on Linux.
# On a Mac it builds and tests every target.
mac-core-check:
	cd mac && swift format lint --strict --recursive Package.swift Sources Tests
	cd mac && swift build --explicit-target-dependency-import-check error
	cd mac && swift test --explicit-target-dependency-import-check error
