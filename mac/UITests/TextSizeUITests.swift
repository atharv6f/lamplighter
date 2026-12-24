// The View menu's text sizes on a chat that asks a question: Bigger, up to
// the largest size, makes a reply's line wider, still one line, above the
// question's card; Command-0
// brings it back to its own size, and Command-plus, typed with or without
// Shift, makes it bigger again.

import XCTest

/// The fixtures' folder in the checkout, beside this test's folder.
private let fixtures = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent()  // UITests
    .deletingLastPathComponent()
    .appendingPathComponent("Fixtures")

final class TextSizeUITests: XCTestCase {
    /// How long the test waits for the app to draw what it waits for.
    private let drawn: TimeInterval = 30

    @MainActor func testTheTextSizesKeepARepliesLineWholeAndTheirKeysWork() throws {
        continueAfterFailure = false
        let app = XCUIApplication()
        let fixture = fixtures.appendingPathComponent("screens/ChatAsk.json")
        // macOS keeps no window state from an earlier run of the test.
        app.launchArguments = ["--fixture", fixture.path, "-ApplePersistenceIgnoreState", "YES"]
        app.launch()
        let reply = app.showing("I need to read the release page")
        XCTAssertTrue(reply.waitForExistence(timeout: drawn))
        // The size is kept between runs, so the test starts from the
        // canvas's own.
        choose("Actual Size", in: app)
        let actual = reply.frame

        // Four steps up from the canvas's own size reach the largest, 1.5.
        for _ in 0..<4 { choose("Bigger", in: app) }
        waitUntil("the reply's line grows") { reply.frame.width > actual.width * 1.4 }
        XCTAssertLessThan(
            reply.frame.height, actual.height * 1.5, "The reply is still one line")
        let question = app.showing("Read this web page?")
        XCTAssertGreaterThanOrEqual(
            question.frame.minY, reply.frame.maxY, "The card lies below the reply")
        keepPicture(of: app, named: "text_bigger")

        app.typeKey("0", modifierFlags: .command)
        waitUntil("Command-0 gives the reply its own size") {
            abs(reply.frame.width - actual.width) < 1
        }
        app.typeKey("=", modifierFlags: .command)
        waitUntil("Command-plus without Shift makes it bigger") {
            reply.frame.width > actual.width * 1.05
        }
        app.typeKey("0", modifierFlags: .command)
        waitUntil("Command-0 again") { abs(reply.frame.width - actual.width) < 1 }
        app.typeKey("=", modifierFlags: [.command, .shift])
        waitUntil("Command-plus with Shift makes it bigger") {
            reply.frame.width > actual.width * 1.05
        }
        // The next test starts at the canvas's size too.
        choose("Actual Size", in: app)
    }

    /// Chooses an item of the View menu.
    @MainActor private func choose(_ item: String, in app: XCUIApplication) {
        app.menuBars.menuBarItems["View"].click()
        app.menuBars.menuItems[item].click()
    }

    /// Waits for a sight the app draws, failing with what was waited for.
    @MainActor private func waitUntil(_ what: String, _ seen: @escaping () -> Bool) {
        let met = expectation(for: NSPredicate { _, _ in seen() }, evaluatedWith: nil)
        met.expectationDescription = what
        wait(for: [met], timeout: drawn)
    }

    @MainActor private func keepPicture(of app: XCUIApplication, named name: String) {
        let picture = XCTAttachment(screenshot: app.windows.firstMatch.screenshot())
        picture.name = name
        picture.lifetime = .keepAlways
        add(picture)
    }
}
