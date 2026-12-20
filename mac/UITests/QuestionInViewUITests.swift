// A chat that opens on a question that waits shows the question's answers,
// since the question closes by itself when its time runs out. On a window
// tall enough for the whole card the card shows from its title as well; on
// the least window it is taller than the chat, and the answers are what
// stays in view, with "Read all of it before you say yes" just above them.
// The trial app steps to the pushing chat's fixture, the window is set to a
// size from its menu, and the fixture is drawn again at that size.

import XCTest

/// The fixtures' folder in the checkout, beside this test's folder.
private let fixtures = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent()  // UITests
    .deletingLastPathComponent()
    .appendingPathComponent("Fixtures")

final class QuestionInViewUITests: XCTestCase {
    /// How long the test waits for the app to draw what it waits for.
    private let drawn: TimeInterval = 30
    /// The card's yes, and its title.
    private let yes = "Push, with Touch ID"
    private let title = "Push this change to site-tools?"

    @MainActor func testTheAnswersOfAQuestionThatWaitsAreInView() throws {
        let app = try launchedOnTheAskingChat()

        choose("1440 × 900: the design's size", in: app)
        app.typeKey("r", modifierFlags: .command)
        XCTAssertTrue(hittable(app.buttons[yes]), "The answers are not in view at 1440 × 900")
        XCTAssertTrue(hittable(app.showing(title)), "The card's title is not in view at 1440 × 900")

        choose("1000 × 640: the least size", in: app)
        app.typeKey("r", modifierFlags: .command)
        XCTAssertTrue(hittable(app.buttons[yes]), "The answers are not in view at 1000 × 640")
        let picture = XCTAttachment(screenshot: app.windows.firstMatch.screenshot())
        picture.name = "question_in_view_least_size"
        picture.lifetime = .keepAlways
        add(picture)
    }

    /// The trial app on a folder that holds only the pushing chat's fixture,
    /// so Reload draws it again.
    @MainActor private func launchedOnTheAskingChat() throws -> XCUIApplication {
        let folder = FileManager.default.temporaryDirectory
            .appendingPathComponent("question-in-view-\(UUID().uuidString)", isDirectory: true)
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        try FileManager.default.copyItem(
            at: fixtures.appendingPathComponent("screens/ChatCode.json"),
            to: folder.appendingPathComponent("ChatCode.json"))
        let app = XCUIApplication()
        // macOS keeps no window state from an earlier run of the test.
        app.launchArguments = ["--fixtures", folder.path, "-ApplePersistenceIgnoreState", "YES"]
        app.launch()
        XCTAssertTrue(app.buttons[yes].waitForExistence(timeout: drawn))
        return app
    }

    /// Waits until the element can be pressed where it is drawn: on screen,
    /// and not under another part of the window.
    @MainActor private func hittable(_ element: XCUIElement) -> Bool {
        let can = NSPredicate(format: "exists == true AND hittable == true")
        let wait = XCTNSPredicateExpectation(predicate: can, object: element)
        return XCTWaiter.wait(for: [wait], timeout: 5) == .completed
    }

    /// Picks an item from the menu bar's Window Size menu.
    @MainActor private func choose(_ item: String, in app: XCUIApplication) {
        app.menuBars.menuBarItems["Window Size"].click()
        app.menuBars.menuItems[item].click()
    }
}
