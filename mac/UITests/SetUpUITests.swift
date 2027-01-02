// The first-time set-up and the tour, pressed through on made-up data: each
// press goes on to the next step, and the tour comes back to the app's own
// home.

import XCTest

private let screens = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent()  // UITests
    .deletingLastPathComponent()
    .appendingPathComponent("Fixtures/screens")

final class SetUpUITests: XCTestCase {
    /// How long the test waits for the app to draw what it waits for.
    private let drawn: TimeInterval = 30

    @MainActor func testSkippingLeadsFromTheCheckToTheEnd() {
        let app = launched(on: "FirstCheck")
        sees("I need an AI model to work.", in: app)
        press("Skip", in: app)
        press("Skip", in: app)
        sees("Pick an app to start with.", in: app)
        press("Skip", in: app)
        sees("You're all set.", in: app)
    }

    @MainActor func testTheChoiceOfAModelLeadsBackToTheOneThatWasFound() {
        let app = launched(on: "FirstCheck.found")
        press("Use another", in: app)
        press("Back", in: app)
        sees("You already have", in: app)
    }

    @MainActor func testTheTourShowsFourPagesAndEndsAtHome() {
        let app = launched(on: "FirstReady")
        press("Show me around", in: app)
        for stop in 1...3 {
            sees("\(stop) of 4", in: app)
            press("Next", in: app)
        }
        sees("4 of 4", in: app)
        press("Done", in: app)
        XCTAssertTrue(app.textViews["Message"].waitForExistence(timeout: drawn))
        XCTAssertFalse(app.showing("4 of 4").exists)
    }

    @MainActor private func launched(on screen: String) -> XCUIApplication {
        let app = XCUIApplication()
        app.launchArguments = [
            "--fixture", screens.appendingPathComponent(screen + ".json").path,
            // macOS keeps no window state from an earlier run of the test.
            "-ApplePersistenceIgnoreState", "YES",
        ]
        app.launch()
        return app
    }

    @MainActor private func sees(_ words: String, in app: XCUIApplication) {
        XCTAssertTrue(app.showing(words).waitForExistence(timeout: drawn), "not shown: \(words)")
    }

    @MainActor private func press(_ words: String, in app: XCUIApplication) {
        let button = app.buttons[words].firstMatch
        XCTAssertTrue(button.waitForExistence(timeout: drawn), "no button: \(words)")
        button.click()
    }
}
