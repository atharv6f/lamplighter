.PHONY: check lint mac-core-check mac-check mac-project mac-app mac-trial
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
	cd mac && swift format lint --strict --recursive Package.swift Sources Tests App TrialApp
	cd mac && swift build --explicit-target-dependency-import-check error
	cd mac && swift test --explicit-target-dependency-import-check error

# What the `mac-app` job checks, on a Mac: the package's own build and tests,
# with the views compiled first so an error there stops it early, then both
# apps through the Xcode project.
mac-check: mac-project
	cd mac && swift build --explicit-target-dependency-import-check error --target Screens
	cd mac && swift build --explicit-target-dependency-import-check error
	cd mac && swift test --explicit-target-dependency-import-check error
	mac/scripts/build_app.sh Lamplighter
	mac/scripts/build_app.sh LamplighterTrial

# The Xcode project, made from mac/project.yml by a pinned XcodeGen.
mac-project:
	cd mac && "$$(scripts/get_xcodegen.sh)" generate --spec project.yml --quiet

# The two apps, as release builds in mac/build/.
mac-app: mac-project
	mac/scripts/build_app.sh Lamplighter

mac-trial: mac-project
	mac/scripts/build_app.sh LamplighterTrial
