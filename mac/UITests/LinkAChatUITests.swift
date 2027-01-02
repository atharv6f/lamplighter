// The list an "@" opens over the message box takes its keys while the owner
// goes on typing in the box: Down moves to the second thing, Return links it
// and sends nothing, and the words typed for it leave the box.

import XCTest

/// The screens' fixtures in the checkout, beside this test's folder.
private let screens = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent()  // UITests
    .deletingLastPathComponent()
    .appendingPathComponent("Fixtures/screens")

final class LinkAChatUITests: XCTestCase {
    /// How long the test waits for the app to draw what it waits for.
    private let drawn: TimeInterval = 30

    @MainActor func testReturnLinksTheHighlightedThing() {
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launchArguments = [
            // The box holds "What did we say about the menu in @din", and the
            // list a chat and a saved fact.
            "--fixture", screens.appendingPathComponent("Chat.linking.json").path,
            // macOS keeps no window state from an earlier run of the test.
            "-ApplePersistenceIgnoreState", "YES",
        ]
        app.launch()
        let fact = app.buttons.matching(
            NSPredicate(format: "label CONTAINS %@", "From Memory")
        ).firstMatch
        XCTAssertTrue(fact.waitForExistence(timeout: drawn))
        // The page opened with the keyboard in the box. A click there would
        // close the list.
        let box = app.textViews["Message"]
        XCTAssertTrue(box.waitForExistence(timeout: drawn))

        app.typeKey(.downArrow, modifierFlags: [])
        app.typeKey(.return, modifierFlags: [])

        XCTAssertTrue(
            app.buttons["Remove"].waitForExistence(timeout: drawn), "Return linked the fact")
        XCTAssertFalse(fact.exists, "The list closed")
        XCTAssertEqual(box.value as? String, "What did we say about the menu in ")

        // The same at the start of what is written, where the cursor stays.
        app.typeKey(.upArrow, modifierFlags: .command)
        app.typeText("@din")
        XCTAssertTrue(fact.waitForExistence(timeout: drawn), "The list opened at the cursor")
        app.typeKey(.escape, modifierFlags: [])
        XCTAssertTrue(fact.waitForNonExistence(timeout: drawn), "Escape closed it")
        app.typeText("ner ")
        XCTAssertEqual(
            box.value as? String, "@dinner What did we say about the menu in ")
    }

    @MainActor func testAListOnTheHomePageFitsAboveTheBox() {
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launchArguments = [
            // The box holds "@", and the list eight chats, which is the most.
            "--fixture", screens.appendingPathComponent("Main.linking.json").path,
            "-ApplePersistenceIgnoreState", "YES",
        ]
        app.launch()
        let first = row("Dinner on Friday", in: app)
        XCTAssertTrue(first.waitForExistence(timeout: drawn))
        XCTAssertTrue(app.textViews["Message"].waitForExistence(timeout: drawn))
        let window = app.windows.firstMatch.frame
        XCTAssertGreaterThanOrEqual(first.frame.minY, window.minY, "The first row is whole")
        XCTAssertTrue(first.isHittable)

        // The keys bring a row further down into sight.
        for _ in 1...7 { app.typeKey(.downArrow, modifierFlags: []) }
        XCTAssertTrue(row("Paint for the kitchen", in: app).isHittable)
    }

    @MainActor private func row(_ title: String, in app: XCUIApplication) -> XCUIElement {
        app.buttons.matching(NSPredicate(format: "label CONTAINS %@", title)).firstMatch
    }
}
