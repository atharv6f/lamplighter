.PHONY: check lint records mac-core-check mac-check mac-ui-test named-screen-tests-exist mac-sweep mac-link-check mac-pack-check mac-project mac-app mac-app-starts mac-trial
check: lint
	uv run pytest -q

# Apart from the tests, because GitHub runs these once and splits the tests
# over several machines.
lint:
	uv run ruff format --check .
	uv run ruff check .
	uv run pyright
	uv run lint-imports

# The owner link's records, in Python for the service and in Swift for the
# Mac app, from the files of contract/owner_link/, one for each area. A pull
# request that changes one runs this, so neither side falls behind it. After
# a merge that two pull requests' records clash in, run it again: the files it
# writes are never joined by hand.
records:
	uv run python -m scripts.owner_records
	uv run python -m scripts.owner_records_swift

# The Mac app's portable code, as the `mac-core` job checks it on Linux.
# On a Mac it builds and tests every target. A Linux machine without that
# Swift gets it first, which takes about a minute, once.
mac-core-check:
	cd mac && PATH="$$(scripts/get_swift.sh):$$PATH" \
		&& swift format lint --strict --recursive Package.swift Sources Tests App PagesApp RemindersApp TrialApp UITests SweepTests \
		&& swift build --explicit-target-dependency-import-check error \
		&& swift test --explicit-target-dependency-import-check error

# What the `mac-app` job checks, on a Mac: the package's own build and tests,
# with the views compiled first so an error there stops it early, then both
# apps through the Xcode project, and the checks on what the built apps hold.
#
# The tests that draw views run apart from the others and one after another.
# All tests of one run start at once otherwise, and most need the main thread,
# which a view holds while it is drawn. On GitHub's Mac, tests then waited for
# it past their limit of a minute.
mac-check: mac-project
	cd mac && swift build --explicit-target-dependency-import-check error --target Screens
	cd mac && swift build --explicit-target-dependency-import-check error
	cd mac && swift test --explicit-target-dependency-import-check error \
		--skip TwoSidedTests --skip '^DesignTests\.' --skip '^ScreensTests\.'
	cd mac && swift test --explicit-target-dependency-import-check error \
		--no-parallel --filter '^(DesignTests|ScreensTests)\.'
	mac/scripts/build_app.sh Lamplighter
	mac/scripts/build_app.sh LamplighterTrial
	mac/scripts/check_built_apps.sh

# The app people install, on a Mac, after `make mac-app` or `make mac-check`
# built it: packed with the service, then started in a new home folder. It is
# signed for this Mac alone.
mac-pack-check:
	uv sync --locked
	uv run python -m scripts.pack --version 0.0 --number 1
	sh scripts/pack/check_packed.sh

# What the `mac-link` job checks, on a Mac: the app's link against the
# service's Python fake, and the whole service, served on a real socket.
mac-link-check:
	uv sync --locked
	cd mac && swift test --explicit-target-dependency-import-check error --filter TwoSidedTests

# The UI test: XCTest starts the trial app on a fixture and drives it. It
# moves the pointer and types, so the `mac-screens` job runs it on GitHub and
# `make mac-check` leaves it out. SCREEN_TESTS names some of its classes, such as
# "MemoryUITests JobsUITests", to run those alone.
mac-ui-test: named-screen-tests-exist mac-project
	rm -rf mac/build/ui-test.xcresult
	xcodebuild test -project mac/Lamplighter.xcodeproj -scheme LamplighterTrial \
		-destination platform=macOS -derivedDataPath mac/build/derived \
		-resultBundlePath mac/build/ui-test.xcresult -quiet \
		$(SCREEN_TESTS:%=-only-testing:LamplighterUITests/%)
	# The nightly sweep is built here too, so a pull request that breaks
	# its code fails now and not at night.
	xcodebuild build-for-testing -project mac/Lamplighter.xcodeproj -scheme LamplighterSweep \
		-destination platform=macOS -derivedDataPath mac/build/derived -quiet

# A mistyped name must not come back as a pass of no test.
named-screen-tests-exist:
	@for name in $(SCREEN_TESTS); do \
		test -e "mac/UITests/$$name.swift" || { echo "There is no $$name." >&2; exit 1; }; \
	done

# The nightly sweep over every fixture, on its own scheme.
mac-sweep: mac-project
	rm -rf mac/build/sweep.xcresult
	xcodebuild test -project mac/Lamplighter.xcodeproj -scheme LamplighterSweep \
		-destination platform=macOS -derivedDataPath mac/build/derived \
		-resultBundlePath mac/build/sweep.xcresult -quiet

# The Xcode project, made from mac/project.yml by a pinned XcodeGen.
mac-project:
	cd mac && "$$(scripts/get_xcodegen.sh)" generate --spec project.yml --quiet

# The two apps, as release builds in mac/build/.
mac-app: mac-project
	mac/scripts/build_app.sh Lamplighter

# macOS loads every library in the built app, and the app ends before it opens
# or reads anything. It fails when macOS refuses one, as it then does at a start.
mac-app-starts:
	mac/build/Lamplighter.app/Contents/MacOS/Lamplighter --only-load

mac-trial: mac-project
	mac/scripts/build_app.sh LamplighterTrial
