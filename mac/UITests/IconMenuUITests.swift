// The menus that are drawn as an icon alone, beside the message box and on a
// skill's page. Each has to be there for VoiceOver, which sees what a screen
// test sees, and has to open.

import XCTest

/// The screens' fixtures in the checkout, beside this test's folder.
private let screens = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent()  // UITests
    .deletingLastPathComponent()
    .appendingPathComponent("Fixtures/screens")

final class IconMenuUITests: XCTestCase {
    /// How long the test waits for the app to draw what it waits for.
    private let drawn: TimeInterval = 30

    @MainActor private func open(_ fixture: String) -> XCUIApplication {
        let app = XCUIApplication()
        app.launchArguments = [
            "--fixture", screens.appendingPathComponent(fixture + ".json").path,
            // macOS keeps no window state from an earlier run of the test.
            "-ApplePersistenceIgnoreState", "YES",
        ]
        app.launch()
        return app
    }

    /// The menu with this name, whatever kind of thing macOS calls it.
    @MainActor private func menu(_ words: String, in app: XCUIApplication) -> XCUIElement {
        app.descendants(matching: .any).matching(NSPredicate(format: "label == %@", words))
            .firstMatch
    }

    @MainActor func testTheMessageBoxsMenuIsThereAndOpens() {
        // It opens with the list of an "@" over the box.
        let app = open("Chat.linking")
        XCTAssertTrue(app.textViews["Message"].waitForExistence(timeout: drawn))
        app.typeKey(.escape, modifierFlags: [])
        let add = menu("Add", in: app)
        XCTAssertTrue(add.waitForExistence(timeout: drawn), app.debugDescription)
        add.click()
        XCTAssertTrue(app.menuItems["Files"].firstMatch.waitForExistence(timeout: drawn))
    }

    @MainActor func testASkillsMenuIsThereAndDeletes() {
        let app = open("Skill")
        let more = menu("More", in: app)
        XCTAssertTrue(more.waitForExistence(timeout: drawn), app.debugDescription)
        more.click()
        app.menuItems["Delete"].firstMatch.click()
        XCTAssertTrue(app.staticTexts["Delete this skill?"].waitForExistence(timeout: drawn))
    }
}
