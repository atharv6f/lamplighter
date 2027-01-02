// The tabs of an artifact as the owner uses them: a press shows another one, a
// double click turns its name into a field, and the menus open beside them.

import XCTest

/// The screens' fixtures in the checkout, beside this test's folder.
private let screens = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent()  // UITests
    .deletingLastPathComponent()
    .appendingPathComponent("Fixtures/screens")

final class ArtifactTabsUITests: XCTestCase {
    /// How long the test waits for the app to draw what it waits for.
    private let drawn: TimeInterval = 30

    @MainActor func testTabsAreShownRenamedAndAdded() throws {
        let app = XCUIApplication()
        app.launchArguments = [
            "--fixture", screens.appendingPathComponent("Chat.tabs.json").path,
            // macOS keeps no window state from an earlier run of the test.
            "-ApplePersistenceIgnoreState", "YES",
        ]
        app.launch()
        let plan = app.buttons["Plan"], budget = app.buttons["Budget"]
        XCTAssertTrue(plan.waitForExistence(timeout: drawn))
        XCTAssertTrue(plan.isSelected)
        XCTAssertFalse(budget.isSelected)

        budget.click()
        let selected = NSPredicate(format: "isSelected == true")
        expectation(for: selected, evaluatedWith: budget)
        waitForExpectations(timeout: drawn)
        XCTAssertFalse(plan.isSelected)
        XCTAssertTrue(app.staticTexts["Paint and lamps"].waitForExistence(timeout: drawn))

        // Its name is a field that has the keys, and Escape leaves it.
        let field = app.textFields["Tab name"]
        budget.doubleClick()
        XCTAssertTrue(field.waitForExistence(timeout: drawn))
        expectation(for: NSPredicate(format: "hasKeyboardFocus == true"), evaluatedWith: field)
        waitForExpectations(timeout: drawn)
        app.typeText("Costs")
        XCTAssertEqual(field.value as? String, "Costs")
        app.typeKey(.escape, modifierFlags: [])
        XCTAssertTrue(field.waitForNonExistence(timeout: drawn))
        XCTAssertTrue(budget.exists)

        // The open tab's own menu, and the one that adds a tab.
        app.buttons["Tab menu"].click()
        for entry in ["Rename", "Duplicate", "Delete"] {
            XCTAssertTrue(app.buttons[entry].waitForExistence(timeout: drawn), entry)
        }
        keepPicture(of: app, "tab_menu")
        assertWhole(["Rename", "Duplicate", "Delete"], in: app)
        app.buttons["Rename"].click()
        XCTAssertTrue(field.waitForExistence(timeout: drawn))
        app.typeKey(.escape, modifierFlags: [])
        app.buttons["Add a tab"].click()
        for entry in ["Document", "Sheet", "Slides", "Page", "Whiteboard"] {
            XCTAssertTrue(app.buttons[entry].waitForExistence(timeout: drawn), entry)
        }
        keepPicture(of: app, "add_a_tab")
        assertWhole(["Document", "Sheet", "Slides", "Page", "Whiteboard"], in: app)
        app.typeKey(.escape, modifierFlags: [])

        // A right click has them too, and moves a tab without a drag.
        plan.rightClick()
        XCTAssertTrue(app.menuItems["Move right"].waitForExistence(timeout: drawn))
        XCTAssertFalse(app.menuItems["Move left"].exists)
        app.typeKey(.escape, modifierFlags: [])

        app.buttons["Send or save"].firstMatch.click()
        for heading in ["Save all tabs as", "Only “Budget”"] {
            XCTAssertTrue(app.staticTexts[heading].waitForExistence(timeout: drawn), heading)
        }
        keepPicture(of: app, "save_tabs")
    }

    /// A menu near the window's edge gives way, so that nothing of it is cut off.
    @MainActor private func assertWhole(_ entries: [String], in app: XCUIApplication) {
        let window = app.windows.firstMatch.frame
        for entry in entries {
            let place = app.buttons[entry].firstMatch.frame
            XCTAssertTrue(window.contains(place), "\(entry) is at \(place) in \(window)")
        }
    }

    @MainActor private func keepPicture(of app: XCUIApplication, _ name: String) {
        let picture = XCTAttachment(screenshot: app.windows.firstMatch.screenshot())
        picture.name = name
        picture.lifetime = .keepAlways
        add(picture)
    }
}
