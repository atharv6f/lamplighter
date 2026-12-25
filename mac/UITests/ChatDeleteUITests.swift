// Deleting a chat as the owner would: from the menu of its row in the side
// menu, with a right click. A sheet asks first; Cancel, and Escape, keep the
// chat, and one press of "Delete" takes it off the list.

import XCTest

/// The screens' fixtures in the checkout, beside this test's folder.
private let screens = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent()  // UITests
    .deletingLastPathComponent()
    .appendingPathComponent("Fixtures/screens")

final class ChatDeleteUITests: XCTestCase {
    /// How long the test waits for the app to draw what it waits for.
    private let drawn: TimeInterval = 30

    @MainActor func testAChatIsDeletedFromItsRowOnceTheOwnerSaysSo() throws {
        let app = XCUIApplication()
        app.launchArguments = [
            // It opens with the sheet asking about the chat it shows.
            "--fixture", screens.appendingPathComponent("ChatDelete.json").path,
            // macOS keeps no window state from an earlier run of the test.
            "-ApplePersistenceIgnoreState", "YES",
        ]
        app.launch()
        let folder = app.textFields["Folder for the export"]
        XCTAssertTrue(folder.waitForExistence(timeout: drawn))
        app.buttons["Cancel"].firstMatch.click()
        XCTAssertTrue(folder.waitForNonExistence(timeout: drawn))

        let named = app.buttons.matching(NSPredicate(format: "label == 'Invoices for 2026'"))
        for keepsTheChat in [true, false] {
            // The row is the one farther left; the other is the page's title.
            let row = try XCTUnwrap(
                named.allElementsBoundByIndex.min { $0.frame.minX < $1.frame.minX })
            row.rightClick()
            app.menuItems["Delete"].firstMatch.click()
            XCTAssertTrue(folder.waitForExistence(timeout: drawn))
            if keepsTheChat {
                app.typeKey(.escape, modifierFlags: [])
                XCTAssertTrue(folder.waitForNonExistence(timeout: drawn))
                XCTAssertEqual(named.count, 2)
            } else {
                app.buttons["Delete"].firstMatch.click()
                XCTAssertTrue(folder.waitForNonExistence(timeout: drawn))
                XCTAssertTrue(named.firstMatch.waitForNonExistence(timeout: drawn))
            }
        }
    }
}
