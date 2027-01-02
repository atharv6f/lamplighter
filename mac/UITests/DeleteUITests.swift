// Deleting as the owner would: a chat from the menu of its row in the side
// menu, with a right click, and a job from its page. A question asks first;
// Cancel, and Escape, keep what it asks about, and one press of "Delete"
// takes it off the list. A chat at work is refused first, and the same
// "Delete" is the one button that asks again. Chats picked together are asked
// about once, and the first that can't go is named. What was deleted is brought
// back, or emptied, on a page of its own.

import XCTest

/// The screens' fixtures in the checkout, beside this test's folder.
private let screens = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent()  // UITests
    .deletingLastPathComponent()
    .appendingPathComponent("Fixtures/screens")

final class DeleteUITests: XCTestCase {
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

    @MainActor func testAChatIsDeletedFromItsRowOnceTheOwnerSaysSo() throws {
        // It opens with the question about the chat it shows.
        let app = open("ChatDelete.json")
        let question = app.staticTexts["Delete this chat?"]
        XCTAssertTrue(question.waitForExistence(timeout: drawn))
        app.buttons["Cancel"].firstMatch.click()
        XCTAssertTrue(question.waitForNonExistence(timeout: drawn))

        let named = app.buttons.matching(NSPredicate(format: "label == 'Invoices for 2026'"))
        for keepsTheChat in [true, false] {
            // The row is the one farther left; the other is the page's title.
            let row = try XCTUnwrap(
                named.allElementsBoundByIndex.min { $0.frame.minX < $1.frame.minX })
            row.rightClick()
            app.menuItems["Delete"].firstMatch.click()
            XCTAssertTrue(question.waitForExistence(timeout: drawn))
            if keepsTheChat {
                app.typeKey(.escape, modifierFlags: [])
                XCTAssertTrue(question.waitForNonExistence(timeout: drawn))
                XCTAssertEqual(named.count, 2)
            } else {
                app.buttons["Delete"].firstMatch.click()
                let why = "Work is going on in this chat."
                let refused = app.staticTexts.matching(
                    NSPredicate(format: "value BEGINSWITH %@ OR label BEGINSWITH %@", why, why))
                XCTAssertTrue(refused.firstMatch.waitForExistence(timeout: drawn))
                XCTAssertFalse(app.buttons["Try again"].exists)
                XCTAssertFalse(app.links["Try again"].exists)
                app.buttons["Delete"].firstMatch.click()
                XCTAssertTrue(question.waitForNonExistence(timeout: drawn))
                XCTAssertTrue(named.firstMatch.waitForNonExistence(timeout: drawn))
            }
        }
    }

    @MainActor func testChatsPickedTogetherAreAskedAboutOnce() {
        let app = open("ChatDelete.picking.json")
        // Three are ticked. One more, and then not.
        let more = app.buttons.matching(NSPredicate(format: "label == 'Tax papers'")).firstMatch
        XCTAssertTrue(more.waitForExistence(timeout: drawn))
        for asked in ["Delete 4 chats?", "Delete 3 chats?"] {
            app.scrollToSee(more)
            more.click()
            app.buttons["Delete"].firstMatch.click()
            let question = app.staticTexts[asked]
            XCTAssertTrue(question.waitForExistence(timeout: drawn))
            app.typeKey(.escape, modifierFlags: [])
            XCTAssertTrue(question.waitForNonExistence(timeout: drawn))
        }
        let picked = app.buttons.matching(NSPredicate(format: "label == 'Dinner on Friday'"))
        let stopped = app.buttons.matching(NSPredicate(format: "label == 'Evening notes'"))
        app.buttons["Delete"].firstMatch.click()
        XCTAssertTrue(app.staticTexts["Delete 3 chats?"].waitForExistence(timeout: drawn))
        app.buttons["Delete 3 chats"].firstMatch.click()
        // The first went. The second is at work, and the question stays for it.
        XCTAssertTrue(
            app.showing("Work is going on in this chat.").waitForExistence(timeout: drawn))
        // Behind an open question macOS tells of nothing in the window.
        app.typeKey(.escape, modifierFlags: [])
        XCTAssertTrue(stopped.firstMatch.waitForExistence(timeout: drawn))
        XCTAssertFalse(picked.firstMatch.exists)
        app.buttons["Delete"].firstMatch.click()
        XCTAssertTrue(app.staticTexts["Delete 2 chats?"].waitForExistence(timeout: drawn))
        app.buttons["Delete 2 chats"].firstMatch.click()
        XCTAssertTrue(stopped.firstMatch.waitForNonExistence(timeout: drawn))
        // All went, so nothing is being picked any more.
        XCTAssertTrue(app.buttons["Move"].firstMatch.waitForNonExistence(timeout: drawn))
    }

    @MainActor func testTheKeysStayInTheQuestion() {
        let app = open("ChatDelete.json")
        let question = app.staticTexts["Delete this chat?"]
        XCTAssertTrue(question.waitForExistence(timeout: drawn))
        // Shift-Tab goes round to the question's last button, and not to the
        // page behind it. The chat is at work, so "Delete" says why it can't go.
        app.typeKey(.tab, modifierFlags: .shift)
        app.typeKey(.space, modifierFlags: [])
        XCTAssertTrue(
            app.showing("Work is going on in this chat.").waitForExistence(timeout: drawn))
        app.typeKey(.escape, modifierFlags: [])
        XCTAssertTrue(question.waitForNonExistence(timeout: drawn))
        // The page has its keys again, and its message box takes them.
        app.typeText("After the question")
        XCTAssertEqual(app.textViews["Message"].value as? String, "After the question")
    }

    @MainActor func testAJobsPageAsksBeforeTheJobGoes() {
        let app = open("Job.deleting.json")
        let question = app.staticTexts["Delete this job?"]
        XCTAssertTrue(question.waitForExistence(timeout: drawn))
        app.typeKey(.escape, modifierFlags: [])
        XCTAssertTrue(question.waitForNonExistence(timeout: drawn))
        // The page's own menu asks again.
        let more = app.buttons["More for this job"]
        XCTAssertTrue(more.waitForExistence(timeout: drawn))
        more.click()
        let delete = app.buttons["Delete"].firstMatch
        XCTAssertTrue(delete.waitForExistence(timeout: drawn))
        delete.click()
        XCTAssertTrue(question.waitForExistence(timeout: drawn))
        app.buttons["Cancel"].firstMatch.click()
        XCTAssertTrue(question.waitForNonExistence(timeout: drawn))
        XCTAssertTrue(more.exists)
    }

    @MainActor func testAJobThatKeepsAPageAsksAboutItToo() {
        let app = open("Job.deletingWithPage.json")
        let too = app.checkBoxes.matching(
            NSPredicate(format: "label CONTAINS 'Also delete its page'")
        )
        .firstMatch
        XCTAssertTrue(too.waitForExistence(timeout: drawn))
        // It stays unless the owner says so.
        XCTAssertEqual(String(describing: too.value ?? ""), "0")
    }

    @MainActor func testADeletedThingIsBroughtBackFromItsRow() {
        let app = open("Deleted.json")
        let bringBack = app.buttons.matching(NSPredicate(format: "label BEGINSWITH 'Bring back'"))
        XCTAssertTrue(bringBack.firstMatch.waitForExistence(timeout: drawn))
        let before = bringBack.count
        bringBack.firstMatch.click()
        let back = "It's back where it was"
        let said = app.staticTexts.matching(
            NSPredicate(format: "value == %@ OR label == %@", back, back))
        XCTAssertTrue(said.firstMatch.waitForExistence(timeout: drawn))
        XCTAssertEqual(bringBack.count, before - 1)
    }

    @MainActor func testEmptyingAsksFirst() {
        let app = open("Deleted.json")
        let empty = app.buttons["Empty"].firstMatch
        XCTAssertTrue(empty.waitForExistence(timeout: drawn))
        empty.click()
        let question = app.staticTexts["Delete everything here for good?"]
        XCTAssertTrue(question.waitForExistence(timeout: drawn))
        app.buttons["Cancel"].firstMatch.click()
        XCTAssertTrue(question.waitForNonExistence(timeout: drawn))
    }
}
