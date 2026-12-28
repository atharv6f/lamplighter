// A menu the app draws in its window answers the keys a Mac menu answers:
// on a chat's own menu, Down highlights "Rename", another Down goes on to the
// next entry and Up comes back, Return presses "Rename", and the chat's name
// field opens.

import XCTest

/// The screens' fixtures in the checkout, beside this test's folder.
private let screens = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent()  // UITests
    .deletingLastPathComponent()
    .appendingPathComponent("Fixtures/screens")

final class MenuKeysUITests: XCTestCase {
    /// How long the test waits for the app to draw what it waits for.
    private let drawn: TimeInterval = 30

    @MainActor func testDownAndReturnPressAnEntryOfAChatsMenu() {
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launchArguments = [
            // The chat's menu is open: "Rename", "Move to folder", "Export
            // this chat", "Delete this chat".
            "--fixture", screens.appendingPathComponent("ChatMenu.json").path,
            // macOS keeps no window state from an earlier run of the test.
            "-ApplePersistenceIgnoreState", "YES",
        ]
        app.launch()
        XCTAssertTrue(app.buttons["Rename"].waitForExistence(timeout: drawn))

        // Down highlights the first entry, and Up there stays on it. Down
        // goes on to the second, and Up comes back.
        app.typeKey(.downArrow, modifierFlags: [])
        app.typeKey(.upArrow, modifierFlags: [])
        app.typeKey(.downArrow, modifierFlags: [])
        app.typeKey(.upArrow, modifierFlags: [])
        let picture = XCTAttachment(screenshot: app.windows.firstMatch.screenshot())
        picture.name = "menu_rename_highlighted"
        picture.lifetime = .keepAlways
        add(picture)
        app.typeKey(.return, modifierFlags: [])

        XCTAssertTrue(
            app.textFields["Name of this chat"].waitForExistence(timeout: drawn),
            "Return pressed the highlighted Rename")
        XCTAssertFalse(app.buttons["Rename"].exists, "The menu closed")
    }
}
