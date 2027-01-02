// The View menu's text sizes on a chat that asks a question: Bigger, up to
// the largest size, gives a reply and the page's address in the card the
// room they have when the chat opens at that size, the reply above the card;
// Command-0 brings it back to its own size, and Command-plus, typed with or
// without Shift, makes it bigger again.

import XCTest

/// The fixtures' folder in the checkout, beside this test's folder.
private let fixtures = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent()  // UITests
    .deletingLastPathComponent()
    .appendingPathComponent("Fixtures")

final class TextSizeUITests: XCTestCase {
    /// How long the test waits for the app to draw what it waits for.
    private let drawn: TimeInterval = 30

    @MainActor func testTextMadeBiggerTakesItsRoomAndTheSizeKeysWork() throws {
        continueAfterFailure = false
        let app = XCUIApplication()
        let fixture = fixtures.appendingPathComponent("screens/ChatAsk.json")
        // macOS keeps no window state from an earlier run of the test.
        app.launchArguments = ["--fixture", fixture.path, "-ApplePersistenceIgnoreState", "YES"]
        app.launch()
        let reply = app.showing("I need to read the release page")
        // The page's address, on the card.
        let address = app.showing("https://larkspur.example.org/releases")
        XCTAssertTrue(reply.waitForExistence(timeout: drawn))
        // The size is kept between runs, so the test starts from the
        // canvas's own.
        choose("Actual Size", in: app)
        let actual = reply.frame

        // Four steps up from the canvas's own size reach the largest, 1.5.
        for _ in 0..<4 { choose("Bigger", in: app) }
        waitUntil("the reply's line grows") { reply.frame.width > actual.width * 1.3 }
        keepPicture(of: app, named: "text_bigger")
        let grown = (reply: reply.frame.size, address: address.frame.size)
        let question = app.showing("Open web page?")
        XCTAssertGreaterThanOrEqual(
            question.frame.minY, reply.frame.maxY, "The card lies below the reply")

        // The app keeps the size, so opened again it lays the page out at
        // 1.5 from the start, with each text measured at that size once.
        // Made bigger while open, each text must take the same room.
        app.terminate()
        app.launch()
        XCTAssertTrue(reply.waitForExistence(timeout: drawn))
        waitUntil("the reply opens at the kept size") {
            reply.frame.width > actual.width * 1.3
        }
        keepPicture(of: app, named: "text_bigger_opened")
        sameSize(grown.reply, reply.frame.size, "The reply")
        sameSize(grown.address, address.frame.size, "The page's address")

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

    @MainActor func testTheAppsNameStaysOnOneLineInTheLeastWindow() {
        let app = XCUIApplication()
        let fixture = fixtures.appendingPathComponent("screens/Artifacts.json")
        app.launchArguments = ["--fixture", fixture.path, "-ApplePersistenceIgnoreState", "YES"]
        app.launch()
        let name = app.buttons.matching(NSPredicate(format: "label BEGINSWITH 'Lamplighter. '"))
            .firstMatch
        XCTAssertTrue(name.waitForExistence(timeout: drawn))
        choose("Actual Size", in: app)
        let actual = name.frame.height
        for _ in 0..<4 { choose("Bigger", in: app) }
        waitUntil("the name grows") { name.frame.height > actual }
        // The window stops at the least size its page can have. It is dragged
        // by its left corner, as the right one can lie outside a small screen.
        app.menuBars.menuBarItems["Window Size"].click()
        app.menuBars.menuItems["1000 × 640: the least size"].click()
        let window = app.windows.firstMatch
        let corner = window.coordinate(withNormalizedOffset: CGVector(dx: 0, dy: 1))
        corner.press(
            forDuration: 0.2, thenDragTo: corner.withOffset(CGVector(dx: 900, dy: -500)))
        keepPicture(of: app, named: "least_window_bigger_text")
        XCTAssertLessThan(window.frame.width, 1_000, "The window was made no smaller")
        // A second line would make it more than half as tall again.
        XCTAssertLessThan(name.frame.height, actual * 1.5 + 1)
        choose("Actual Size", in: app)
    }

    /// Checks that a text made bigger while open takes the room it takes
    /// when the page opens at that size. A text given the room of its old
    /// size wraps its words out of it, over what lies below.
    private func sameSize(_ grown: CGSize, _ opened: CGSize, _ what: String) {
        XCTAssertEqual(grown.width, opened.width, accuracy: 1, "\(what) is as wide")
        XCTAssertEqual(grown.height, opened.height, accuracy: 1, "\(what) is as tall")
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
