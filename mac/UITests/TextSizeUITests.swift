// The View menu's text sizes on a chat that asks a question: Bigger, up to
// the largest size, gives a reply and the page's address in the card room
// for all their lines, the reply above the card; Command-0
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
        // The page's address, in its grey box on the card.
        let address = app.showing("https://larkspur.example.org/releases")
        XCTAssertTrue(reply.waitForExistence(timeout: drawn))
        // The size is kept between runs, so the test starts from the
        // canvas's own, where each of the two is one line.
        choose("Actual Size", in: app)
        let actual = reply.frame
        let actualAddress = address.frame

        // Four steps up from the canvas's own size reach the largest, 1.5.
        for _ in 0..<4 { choose("Bigger", in: app) }
        waitUntil("the reply's line grows") { reply.frame.width > actual.width * 1.4 }
        keepPicture(of: app, named: "text_bigger")
        takesItsLines(reply, wasOneLine: actual, at: 1.5, "The reply")
        takesItsLines(address, wasOneLine: actualAddress, at: 1.5, "The page's address")
        let question = app.showing("Read this web page?")
        XCTAssertGreaterThanOrEqual(
            question.frame.minY, reply.frame.maxY, "The card lies below the reply")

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

    /// Checks that a text drawn bigger has room for all its lines: kept on
    /// one line, it is `scale` times as wide; wrapped in the room it has,
    /// it is at least two lines tall. A text given the height of one line
    /// while its words take two draws its second line over what lies under
    /// it.
    @MainActor private func takesItsLines(
        _ text: XCUIElement, wasOneLine actual: CGRect, at scale: CGFloat, _ what: String
    ) {
        let line = actual.height * scale
        if text.frame.width >= actual.width * scale - 3 {
            XCTAssertLessThan(text.frame.height, line * 1.5, "\(what) is one line")
        } else {
            XCTAssertGreaterThanOrEqual(
                text.frame.height, line * 1.9,
                "\(what) wraps, \(text.frame.width) wide, so it needs two lines' height")
        }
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
