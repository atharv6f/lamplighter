// The lists of the side menu as the owner uses them: the switch between the
// chats and what needs them, the menu that starts selecting and deletes every
// chat, a Command-click and a Shift-click, and a folder's own menu.

import XCTest

/// The screens' fixtures in the checkout, beside this test's folder.
private let screens = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent()  // UITests
    .deletingLastPathComponent()
    .appendingPathComponent("Fixtures/screens")

extension XCUIApplication {
    /// Opens the menu beside the side menu's lists.
    @MainActor func openTheMenuOfTheChats() {
        let more = descendants(matching: .any).matching(
            NSPredicate(format: "label == 'More for chats'")
        ).firstMatch
        // What was drawn instead says why it isn't there.
        XCTAssertTrue(more.waitForExistence(timeout: 30), debugDescription)
        more.click()
    }
}

final class SideListUITests: XCTestCase {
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

    @MainActor private func button(_ words: String, in app: XCUIApplication) -> XCUIElement {
        app.buttons.matching(NSPredicate(format: "label == %@", words)).firstMatch
    }

    @MainActor func testTheTabListsWhatNeedsYouAndTheChatsComeBack() {
        let app = open("Main")
        let tab = app.buttons.matching(NSPredicate(format: "label BEGINSWITH 'Needs you, '"))
            .firstMatch
        XCTAssertTrue(tab.waitForExistence(timeout: drawn))
        let chat = button("Invoices for 2026", in: app)
        XCTAssertTrue(chat.waitForExistence(timeout: drawn))
        tab.click()
        XCTAssertTrue(chat.waitForNonExistence(timeout: drawn))
        button("Chats", in: app).click()
        XCTAssertTrue(chat.waitForExistence(timeout: drawn))
    }

    @MainActor func testSelectingStartsFromTheMenuAndFromAClick() {
        let app = open("Main")
        app.openTheMenuOfTheChats()
        app.menuItems["Select chats"].firstMatch.click()
        XCTAssertTrue(app.staticTexts["0 selected"].waitForExistence(timeout: drawn))
        button("Select all", in: app).click()
        XCTAssertTrue(app.staticTexts["0 selected"].waitForNonExistence(timeout: drawn))
        button("Cancel", in: app).click()

        let first = button("Invoices for 2026", in: app)
        XCTAssertTrue(first.waitForExistence(timeout: drawn))
        XCUIElement.perform(withKeyModifiers: .command) { first.click() }
        XCTAssertTrue(app.staticTexts["1 selected"].waitForExistence(timeout: drawn))
        let fourth = button("Dinner on Friday", in: app)
        XCUIElement.perform(withKeyModifiers: .shift) { fourth.click() }
        XCTAssertTrue(app.staticTexts["4 selected"].waitForExistence(timeout: drawn))
        // "Move" is a menu, so VoiceOver could miss it.
        let move = app.descendants(matching: .any).matching(
            NSPredicate(format: "label == 'Move' OR title == 'Move'")
        ).firstMatch
        XCTAssertTrue(move.waitForExistence(timeout: drawn), app.debugDescription)
        move.click()
        XCTAssertTrue(
            app.menuItems["Take out of folder"].firstMatch.waitForExistence(timeout: drawn))
    }

    @MainActor func testDeletingAllAsksWithTheNumber() {
        // It opens with the question. Two of the eleven wait for an answer, so
        // they stay.
        let app = open("ChatDelete.every")
        let question = app.staticTexts["Delete 9 chats?"]
        XCTAssertTrue(question.waitForExistence(timeout: drawn))
        app.buttons["Cancel"].firstMatch.click()
        XCTAssertTrue(question.waitForNonExistence(timeout: drawn))
        // The menu asks it again.
        app.openTheMenuOfTheChats()
        app.menuItems["Delete all chats"].firstMatch.click()
        XCTAssertTrue(question.waitForExistence(timeout: drawn))
        XCTAssertTrue(app.buttons["Delete 9 chats"].exists)
        // Escape takes it back wherever Tab took the keyboard.
        app.typeKey(.tab, modifierFlags: [])
        app.typeKey(.escape, modifierFlags: [])
        XCTAssertTrue(question.waitForNonExistence(timeout: drawn))
    }

    @MainActor func testAFoldersMenuRenamesItOnItsPage() {
        let app = open("Main")
        let folder = button("Home", in: app)
        XCTAssertTrue(folder.waitForExistence(timeout: drawn))
        folder.rightClick()
        XCTAssertTrue(app.menuItems["Select its chats"].firstMatch.exists)
        app.menuItems["Rename"].firstMatch.click()
        // While it holds the keyboard macOS doesn't call the field a text field.
        let field = app.descendants(matching: .any)["Folder name"].firstMatch
        XCTAssertTrue(field.waitForExistence(timeout: drawn))
    }
}
