// Lists over the message box are picked from without leaving the keyboard: Tab
// or the right arrow takes the highlighted skill after a "/", and the
// highlighted model in the search of the menu beside the send button.

import XCTest

/// The screens' fixtures in the checkout, beside this test's folder.
private let screens = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent()  // UITests
    .deletingLastPathComponent()
    .appendingPathComponent("Fixtures/screens")

final class PickByKeyUITests: XCTestCase {
    /// How long the test waits for the app to draw what it waits for.
    private let drawn: TimeInterval = 30

    @MainActor func testTabRightAndReturnPickASkill() {
        continueAfterFailure = false
        // The box holds "/", so the list is open.
        let app = opened("ChatSkillPick")
        let list = app.staticTexts["Use a skill"]
        let box = app.textViews["Message"]
        for key in [XCUIKeyboardKey.return, .tab, .rightArrow] {
            XCTAssertTrue(list.waitForExistence(timeout: drawn), "The list is open")
            app.typeKey(.downArrow, modifierFlags: [])
            app.typeKey(key, modifierFlags: [])
            XCTAssertTrue(list.waitForNonExistence(timeout: drawn), "The key closed the list")
            XCTAssertTrue(app.staticTexts["weekly-summary"].exists, "It picked the second skill")
            XCTAssertEqual(box.value as? String, "", "The word typed for it left the box")
            // The keyboard is still in the box: the next word lands there.
            app.typeText("/")
        }
        XCTAssertTrue(list.waitForExistence(timeout: drawn))
        app.typeKey(.escape, modifierFlags: [])
        XCTAssertTrue(list.waitForNonExistence(timeout: drawn), "Escape closed the list")
    }

    @MainActor func testTheMenusSearchPicksAModelByKey() {
        continueAfterFailure = false
        let app = opened("Main.pickingModel")
        let search = app.textFields["Find a model"]
        XCTAssertTrue(search.waitForExistence(timeout: drawn))

        search.typeText("qwen")
        app.typeKey(.tab, modifierFlags: [])
        // Its row in the list, and the button under the menu.
        XCTAssertTrue(named("Qwen4 35B", in: app).waitForExistence(timeout: drawn))
        XCTAssertEqual(search.value as? String, "", "The search is ready for another word")

        search.typeText("opus 5.6")
        app.typeKey(.rightArrow, modifierFlags: [])
        XCTAssertTrue(named("Claude Opus 5.6", in: app).waitForExistence(timeout: drawn))
        XCTAssertEqual(search.value as? String, "")

        // With nothing typed Down starts at the first model.
        app.typeKey(.downArrow, modifierFlags: [])
        app.typeKey(.downArrow, modifierFlags: [])
        let picture = XCTAttachment(screenshot: app.windows.firstMatch.screenshot())
        picture.name = "menu_second_model_highlighted"
        picture.lifetime = .keepAlways
        add(picture)
        XCTAssertTrue(app.staticTexts["Thinking"].exists, "The rest of the menu stays in view")
        let second = named("Qwen4 35B", in: app)
        XCTAssertFalse(second.exists, "The highlight alone picks nothing")
        app.typeKey(.return, modifierFlags: [])
        XCTAssertTrue(second.waitForExistence(timeout: drawn), "Return picks it, nothing typed")

        search.typeText("opus 5.6")
        app.typeKey(.return, modifierFlags: [])
        XCTAssertTrue(
            named("Claude Opus 5.6", in: app).waitForExistence(timeout: drawn),
            "Return picks what was found")
    }

    /// The second button with a model's name, there once the model is picked.
    @MainActor private func named(_ model: String, in app: XCUIApplication) -> XCUIElement {
        app.buttons.matching(NSPredicate(format: "label CONTAINS %@", model)).element(boundBy: 1)
    }

    @MainActor private func opened(_ screen: String) -> XCUIApplication {
        let app = XCUIApplication()
        app.launchArguments = [
            "--fixture", screens.appendingPathComponent("\(screen).json").path,
            // macOS keeps no window state from an earlier run of the test.
            "-ApplePersistenceIgnoreState", "YES",
        ]
        app.launch()
        return app
    }
}
