// A chat's rename field takes the owner's keys as it opens from the chat's
// menu: typing straight away, with no click on the field, renames.

import XCTest

/// The screens' fixtures in the checkout, beside this test's folder.
private let screens = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent()  // UITests
    .deletingLastPathComponent()
    .appendingPathComponent("Fixtures/screens")

final class ChatRenameUITests: XCTestCase {
    /// How long the test waits for the app to draw what it waits for.
    private let drawn: TimeInterval = 30

    @MainActor func testTheRenameFieldTakesTheKeysAsItOpens() throws {
        let app = XCUIApplication()
        app.launchArguments = [
            "--fixture", screens.appendingPathComponent("ChatMenu.json").path,
            // macOS keeps no window state from an earlier run of the test.
            "-ApplePersistenceIgnoreState", "YES",
        ]
        app.launch()
        // The trial app opens the chat with its menu shut, so the menu is
        // opened as the owner opens it.
        let menu = app.buttons["More about this chat"].firstMatch
        XCTAssertTrue(menu.waitForExistence(timeout: drawn))
        menu.click()
        let rename = app.buttons["Rename"].firstMatch
        XCTAssertTrue(rename.waitForExistence(timeout: drawn))
        rename.click()
        let field = app.textFields["Name of this chat"].firstMatch
        XCTAssertTrue(field.waitForExistence(timeout: drawn))
        // No click on the field. It opens with the name selected, so the
        // keys replace it or follow it; either way they reach the field.
        app.typeText("Tagus")
        let typed = NSPredicate(format: "value ENDSWITH 'Tagus'")
        expectation(for: typed, evaluatedWith: field)
        waitForExpectations(timeout: drawn)
    }
}
