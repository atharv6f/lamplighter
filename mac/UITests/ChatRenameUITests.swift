// Renaming a chat as the owner would: in its row of the side menu, by its
// title, from the row's dots, and by a right click. The field takes the keys
// as it opens, with no click on it; Return, or a press on an empty part of the
// page, saves; and the new name shows in the title and in the row.

import XCTest

/// The screens' fixtures in the checkout, beside this test's folder.
private let screens = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent()  // UITests
    .deletingLastPathComponent()
    .appendingPathComponent("Fixtures/screens")

final class ChatRenameUITests: XCTestCase {
    /// How long the test waits for the app to draw what it waits for.
    private let drawn: TimeInterval = 30
    /// How wide a side row's dots are, and the gap after them at the row's
    /// right, in points, as Design draws them.
    private let dotsWidth: CGFloat = 23
    private let gapAfterDots: CGFloat = 8

    @MainActor func testAChatIsRenamedFromItsRowAndByItsTitle() throws {
        let app = XCUIApplication()
        app.launchArguments = [
            // It opens with the first chat's row being renamed.
            "--fixture", screens.appendingPathComponent("Chat.renamingRow.json").path,
            // macOS keeps no window state from an earlier run of the test.
            "-ApplePersistenceIgnoreState", "YES",
        ]
        app.launch()
        let field = app.textFields["Name of this chat"]
        XCTAssertTrue(field.waitForExistence(timeout: drawn))
        type("Invoices for 2027", in: field, of: app)
        app.typeKey(.return, modifierFlags: [])
        XCTAssertTrue(field.waitForNonExistence(timeout: drawn))
        let named = app.buttons.matching(NSPredicate(format: "label == 'Invoices for 2027'"))
        XCTAssertTrue(named.element(boundBy: 1).waitForExistence(timeout: drawn))
        XCTAssertEqual(named.count, 2, "The name shows in the row and in the title")

        // The title is the one farther right.
        let title = try XCTUnwrap(
            named.allElementsBoundByIndex.max { $0.frame.minX < $1.frame.minX })
        // Kept from here: the title is found by its words, which change next.
        let titleStart = title.frame.minX
        title.click()
        XCTAssertTrue(field.waitForExistence(timeout: drawn))
        type("Tax invoices", in: field, of: app)
        // Beside the title, on the page's head, there is nothing to press.
        field.coordinate(withNormalizedOffset: CGVector(dx: 1, dy: 0.5))
            .withOffset(CGVector(dx: 60, dy: 0)).press(forDuration: 0.05)
        XCTAssertTrue(field.waitForNonExistence(timeout: drawn))
        let renamed = app.buttons.matching(NSPredicate(format: "label == 'Tax invoices'"))
        XCTAssertTrue(renamed.element(boundBy: 1).waitForExistence(timeout: drawn))

        // Both of the row's menus open its field, and Escape leaves the name
        // as it was.
        for opensMenu in [pressDots, rightClick] {
            let row = try XCTUnwrap(
                renamed.allElementsBoundByIndex.min { $0.frame.minX < $1.frame.minX })
            opensMenu(row, app)
            app.menuItems["Rename"].firstMatch.click()
            XCTAssertTrue(field.waitForExistence(timeout: drawn))
            XCTAssertLessThan(field.frame.minX, titleStart, "The field is in the row")
            type("Not this", in: field, of: app)
            app.typeKey(.escape, modifierFlags: [])
            XCTAssertTrue(field.waitForNonExistence(timeout: drawn))
            XCTAssertEqual(renamed.count, 2)
        }
    }

    /// Presses the dots that a row shows while the pointer is over it. They
    /// are hidden from VoiceOver, and so from the test, so it presses where
    /// they are drawn: at the row's right, half their width and the gap
    /// after them in from its edge.
    @MainActor private func pressDots(of row: XCUIElement, in app: XCUIApplication) {
        row.hover()
        let dots = row.coordinate(withNormalizedOffset: CGVector(dx: 1, dy: 0.5))
            .withOffset(CGVector(dx: -(dotsWidth / 2 + gapAfterDots), dy: 0))
        dots.hover()
        let picture = XCTAttachment(screenshot: app.windows.firstMatch.screenshot())
        picture.name = "chat_row_dots"
        picture.lifetime = .keepAlways
        add(picture)
        dots.click()
    }

    @MainActor private func rightClick(on row: XCUIElement, in app: XCUIApplication) {
        row.rightClick()
    }

    /// Types with no click on the field. It opens with its words selected,
    /// so what is typed takes their place.
    @MainActor private func type(_ words: String, in field: XCUIElement, of app: XCUIApplication) {
        let focused = NSPredicate(format: "hasKeyboardFocus == true")
        expectation(for: focused, evaluatedWith: field)
        waitForExpectations(timeout: drawn)
        app.typeText(words)
        XCTAssertEqual(field.value as? String, words)
    }
}
