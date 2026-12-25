.PHONY: check lint records mac-core-check mac-check mac-ui-test mac-sweep mac-link-check mac-project mac-app mac-trial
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
# Mac app, from contract/owner_link.json. A pull request that changes the
# schema runs this, so neither side falls behind it.
records:
	uv run python -m scripts.owner_records
	uv run python -m scripts.owner_records_swift

# The Mac app's portable code, as the `mac-core` job checks it on Linux.
# On a Mac it builds and tests every target.
mac-core-check:
	cd mac && swift format lint --strict --recursive Package.swift Sources Tests App TrialApp UITests SweepTests
	cd mac && swift build --explicit-target-dependency-import-check error
	cd mac && swift test --explicit-target-dependency-import-check error

# What the `mac-app` job checks, on a Mac: the package's own build and tests,
# with the views compiled first so an error there stops it early, then both
# apps through the Xcode project, and the checks on what the built apps hold.
mac-check: mac-project
	cd mac && swift build --build-tests
	-cd mac && swift test --skip-build --no-parallel --filter TalkTableTests; echo "TALK TABLE TESTS EXIT $$?"
	-cd mac && swift test --skip-build --no-parallel --filter ChatPageEndTests; echo "END TESTS EXIT $$?"
	-cd mac && swift test --skip-build --filter DesignTests; echo "DESIGN TESTS EXIT $$?"
	ls -t ~/Library/Logs/DiagnosticReports 2>/dev/null | head -5 || true

# What the `mac-link` job checks, on a Mac: the app's link against the
# service's Python fake, and the whole service, served on a real socket.
mac-link-check:
	uv sync --locked
	cd mac && swift test --explicit-target-dependency-import-check error --filter TwoSidedTests

# The UI test: XCTest starts the trial app on a fixture and drives it. It
# moves the pointer and types, so the `mac-app` job runs it on GitHub and
# `make mac-check` leaves it out.
mac-ui-test: mac-project
	rm -rf mac/build/ui-test.xcresult
	xcodebuild test -project mac/Lamplighter.xcodeproj -scheme LamplighterTrial \
		-destination platform=macOS -derivedDataPath mac/build/derived \
		-resultBundlePath mac/build/ui-test.xcresult -quiet \
		-only-testing:LamplighterUITests/ChatUITests/testAMessageSentInAChatShowsItsReply \
		-only-testing:LamplighterUITests/ChatAskUITests/testOnePressAnswersAQuestionInAChat \
		-only-testing:LamplighterUITests/ChatScrollUITests/testTheWheelReadsEachOlderPageUpToTheFirstMessage \
		-only-testing:LamplighterUITests/FocusRingUITests/testEachTabStopOnAChatShowsWhereTheKeyboardIs \
		-only-testing:LamplighterUITests/TextSizeUITests/testTextMadeBiggerTakesItsRoomAndTheSizeKeysWork \
		|| true
	xcrun xcresulttool get test-results summary --path mac/build/ui-test.xcresult
	false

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

mac-trial: mac-project
	mac/scripts/build_app.sh LamplighterTrial
