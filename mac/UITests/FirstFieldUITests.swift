// The first field of a form the owner opens to type into takes the keys as
// it opens: a rule's form, a new skill's name, a skill's link, the day's
// spend limit, and a new folder's name in the side menu and in a chat's menu.
// Typing straight away, with no click on the field, puts the words in it.

import XCTest

/// The screens' fixtures in the checkout, beside this test's folder.
private let screens = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent()  // UITests
    .deletingLastPathComponent()
    .appendingPathComponent("Fixtures/screens")

final class FirstFieldUITests: XCTestCase {
    /// How long the test waits for the app to draw what it waits for.
    private let drawn: TimeInterval = 30

    /// The trial app on one screen's fixture.
    @MainActor private func launched(on fixture: String) -> XCUIApplication {
        // A step that went wrong ends the test there, so a later step cannot
        // press something else with the same words and pass.
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launchArguments = [
            "--fixture", screens.appendingPathComponent("\(fixture).json").path,
            // macOS keeps no window state from an earlier run of the test.
            "-ApplePersistenceIgnoreState", "YES",
        ]
        app.launch()
        return app
    }

    /// Waits for the field to take the keys, types with no click on it, and
    /// waits for the words to reach it. Taking the focus may select the words
    /// already there, so the new ones replace them or follow them; either way
    /// they end the field's value.
    @MainActor private func typeIntoTheFocus(
        _ words: String, of app: XCUIApplication, reaching field: XCUIElement
    ) {
        let focused = NSPredicate(format: "hasKeyboardFocus == true")
        expectation(for: focused, evaluatedWith: field)
        waitForExpectations(timeout: drawn)
        app.typeText(words)
        let typed = NSPredicate(format: "value ENDSWITH %@", words)
        expectation(for: typed, evaluatedWith: field)
        waitForExpectations(timeout: drawn)
    }

    @MainActor func testTheRuleFormsFieldTakesTheKeysAsTheFormOpens() throws {
        let app = launched(on: "SetPermissions")
        let addRule = app.buttons.matching(NSPredicate(format: "label BEGINSWITH 'Add a rule'"))
            .firstMatch
        XCTAssertTrue(addRule.waitForExistence(timeout: drawn))
        app.bringAboveTheMessageBox(addRule)
        addRule.click()
        let field = app.textFields.firstMatch
        XCTAssertTrue(field.waitForExistence(timeout: drawn))
        typeIntoTheFocus("made-up-command", of: app, reaching: field)
    }

    @MainActor func testANewSkillsNameTakesTheKeysAsTheFormOpens() throws {
        let app = launched(on: "SkillWrite")
        let field = app.textFields.firstMatch
        XCTAssertTrue(field.waitForExistence(timeout: drawn))
        typeIntoTheFocus("made-up-skill", of: app, reaching: field)
    }

    @MainActor func testASkillsLinkTakesTheKeysAndTurnsOnLook() throws {
        // From the three ways, since the field comes in place of them.
        let app = launched(on: "SkillAdd")
        let paste = app.buttons.matching(NSPredicate(format: "label BEGINSWITH 'Paste a link'"))
            .firstMatch
        XCTAssertTrue(paste.waitForExistence(timeout: drawn))
        paste.click()
        let field = app.textFields["Link"]
        XCTAssertTrue(field.waitForExistence(timeout: drawn))
        XCTAssertFalse(app.buttons["Look"].isEnabled)
        typeIntoTheFocus("https://example.com/made-up", of: app, reaching: field)
        XCTAssertTrue(app.buttons["Look"].isEnabled)
    }

    @MainActor func testANewFoldersNameTakesTheKeysInTheSideMenu() throws {
        let app = launched(on: "FolderNew")
        let newFolder = app.buttons.matching(NSPredicate(format: "label == 'New folder'"))
            .firstMatch
        XCTAssertTrue(newFolder.waitForExistence(timeout: drawn))
        newFolder.click()
        let field = app.textFields["Name of the new folder"]
        XCTAssertTrue(field.waitForExistence(timeout: drawn))
        typeIntoTheFocus("made-up-folder", of: app, reaching: field)
    }

    @MainActor func testANewFoldersNameTakesTheKeysInTheChatsMenu() throws {
        // The fixture opens with the chat's menu open at its folders. Its
        // New folder is at the right of the page; the side menu's own New
        // folder is further left.
        let app = launched(on: "ChatMove")
        pressRightmost("New folder", in: app)
        let field = app.textFields["Name of the new folder"]
        XCTAssertTrue(field.waitForExistence(timeout: drawn))
        let sideMenu = app.buttons["Search"].firstMatch.frame
        XCTAssertGreaterThan(field.frame.minX, sideMenu.maxX, "The field is in the chat's menu")
        typeIntoTheFocus("made-up-folder", of: app, reaching: field)
    }

    /// Presses the rightmost element with these words, once one is drawn.
    @MainActor private func pressRightmost(_ label: String, in app: XCUIApplication) {
        let found = app.descendants(matching: .any).matching(
            NSPredicate(format: "label == %@", label))
        XCTAssertTrue(found.firstMatch.waitForExistence(timeout: drawn), label)
        found.allElementsBoundByIndex.max { $0.frame.maxX < $1.frame.maxX }?.click()
    }

    @MainActor func testALimitsFieldTakesTheKeysAsItOpens() throws {
        let app = launched(on: "SetUsageLimits")
        // By the name VoiceOver says, as two of the limits are called "Spend".
        let limit = app.buttons["Spend in a day"]
        XCTAssertTrue(limit.waitForExistence(timeout: drawn))
        limit.click()
        let field = app.textFields["Spend in a day"]
        XCTAssertTrue(field.waitForExistence(timeout: drawn))
        typeIntoTheFocus("7", of: app, reaching: field)
    }
}
