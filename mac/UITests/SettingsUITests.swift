// The settings' own controls, pressed as the owner would: a switch turns, what
// a kind of work may do opens as a list of three, each allowed thing has its
// own "Remove", a page under General opens from its row and goes back, and the
// look picked is the one shown.

import XCTest

/// The screens' fixtures in the checkout, beside this test's folder.
private let screens = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent()  // UITests
    .deletingLastPathComponent()
    .appendingPathComponent("Fixtures/screens")

final class SettingsUITests: XCTestCase {
    /// How long the test waits for the app to draw what it waits for.
    private let drawn: TimeInterval = 30

    @MainActor private func open(_ fixture: String) -> XCUIApplication {
        let app = XCUIApplication()
        app.launchArguments = [
            "--fixture", screens.appendingPathComponent(fixture).path,
            // macOS keeps no window state from an earlier run of the test.
            "-ApplePersistenceIgnoreState", "YES",
        ]
        app.launch()
        return app
    }

    @MainActor func testASwitchTurnsWhereItIsPressed() throws {
        let app = open("SetNotifications.json")
        let told = app.checkBoxes["A long answer is ready"]
        XCTAssertTrue(told.waitForExistence(timeout: drawn))
        let before = try XCTUnwrap(told.value as? Int)
        told.click()
        expectation(for: NSPredicate(format: "value == %d", 1 - before), evaluatedWith: told)
        waitForExpectations(timeout: drawn)
    }

    @MainActor func testAKindOfWorkOpensItsThreeChoices() throws {
        let app = open("SetPermissions.json")
        let commands = app.buttons["Run commands, Ask"]
        XCTAssertTrue(commands.waitForExistence(timeout: drawn))
        XCTAssertFalse(app.buttons["Never"].exists)
        commands.click()
        XCTAssertTrue(app.buttons["Never"].waitForExistence(timeout: drawn))
        XCTAssertTrue(app.buttons["Allow"].exists)
        app.typeKey(.escape, modifierFlags: [])
        XCTAssertTrue(app.buttons["Never"].waitForNonExistence(timeout: drawn))
        XCTAssertTrue(app.buttons["Remove House papers"].exists)
    }

    @MainActor func testAPageUnderGeneralOpensFromItsRowAndGoesBack() throws {
        let app = open("SetGeneral.json")
        let row = app.buttons["Keyboard shortcuts"].firstMatch
        XCTAssertTrue(row.waitForExistence(timeout: drawn))
        app.bringAboveTheMessageBox(row)
        row.click()
        XCTAssertTrue(app.showing("Stop what it's doing").waitForExistence(timeout: drawn))
        app.buttons["General"].firstMatch.click()
        XCTAssertTrue(app.checkBoxes["Show in the menu bar"].waitForExistence(timeout: drawn))
    }

    @MainActor func testTheLookPickedIsTheOneShown() throws {
        let app = open("SetGeneral.json")
        let look = app.buttons["Same as the Mac"].firstMatch
        XCTAssertTrue(look.waitForExistence(timeout: drawn))
        look.click()
        let dark = app.buttons["Dark"].firstMatch
        XCTAssertTrue(dark.waitForExistence(timeout: drawn))
        dark.click()
        // The menu is gone and the row says what was picked.
        XCTAssertTrue(app.buttons["Light"].waitForNonExistence(timeout: drawn))
        XCTAssertTrue(app.buttons["Dark"].firstMatch.exists)
        let picture = XCTAttachment(screenshot: app.windows.firstMatch.screenshot())
        picture.name = "settings_dark"
        picture.lifetime = .keepAlways
        add(picture)
    }
}
