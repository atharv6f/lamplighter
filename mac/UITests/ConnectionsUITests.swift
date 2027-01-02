// The connections pages' UI test: the trial app started on the review of a
// connector whose tools changed, through the scripted link. Approving the
// tools is answered with a challenge for the strong yes, and the page draws
// its card under the button, with the service's words and "Confirm". And each field of
// signing in takes what is typed after a click into it. And what is asked in the page's
// box is answered over it, with the page still there.

import XCTest

/// The screens' fixtures in the checkout, beside this test's folder.
private let screens = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent()  // UITests
    .deletingLastPathComponent()
    .appendingPathComponent("Fixtures/screens")

final class ConnectionsUITests: XCTestCase {
    /// How long the test waits for the app to draw what it waits for.
    private let drawn: TimeInterval = 30

    @MainActor func testAnApprovalTheServiceChallengesDrawsItsCard() throws {
        let app = launched(on: "ConnectorReview")
        let approve = app.buttons["Allow"]
        XCTAssertTrue(approve.waitForExistence(timeout: drawn))
        app.bringAboveTheMessageBox(approve)
        approve.click()

        let confirm = app.buttons["Confirm"]
        let carded = confirm.waitForExistence(timeout: drawn)
        let picture = XCTAttachment(screenshot: app.windows.firstMatch.screenshot())
        picture.name = "connector_approval_card"
        picture.lifetime = .keepAlways
        add(picture)
        XCTAssertTrue(carded, "No card for the challenge under Allow")
        // The page scrolls for the card by itself, so none of it is under the
        // message box. The scroll comes a moment after the card.
        let box = app.textViews["Message"]
        for _ in 0..<10 where confirm.frame.midY > box.frame.minY - 60 {
            RunLoop.current.run(until: Date().addingTimeInterval(0.5))
        }
        XCTAssertLessThanOrEqual(
            confirm.frame.midY, box.frame.minY - 60, "The card is under the message box")
        // A text's value can be styled text, which a query's predicate
        // cannot search, so each text is read here.
        let statement = app.staticTexts.allElementsBoundByIndex.first {
            String(describing: $0.value ?? "").hasPrefix("Let your chats use Notion")
        }
        XCTAssertNotNil(statement, "The card does not say what is approved")
        XCTAssertTrue(app.buttons["Cancel"].exists)
    }

    @MainActor func testAnAnswerComesOverTheBoxAndOpensAsItsChat() throws {
        let app = launched(on: "Connections")
        let box = app.textViews["Message"]
        XCTAssertTrue(box.waitForExistence(timeout: drawn))
        ask("What can you use without asking me?", in: app)
        let answer = app.showing("I can read your mail and your events")
        XCTAssertTrue(answer.waitForExistence(timeout: drawn), "No answer over the box")
        XCTAssertTrue(app.buttons["Permissions"].exists, "The answer opens no page")
        // The page's title, so the page is still under the answer.
        XCTAssertTrue(app.showing("Connections").exists)
        let picture = XCTAttachment(screenshot: app.windows.firstMatch.screenshot())
        picture.name = "answer_over_the_box"
        picture.lifetime = .keepAlways
        add(picture)

        app.links["Open as a chat"].click()
        XCTAssertTrue(app.links["Open as a chat"].waitForNonExistence(timeout: drawn))
        XCTAssertTrue(answer.waitForExistence(timeout: drawn), "Its chat did not open")
    }

    @MainActor func testAClosedAnswerLeavesThePageAsItWas() throws {
        let app = launched(on: "Connections")
        XCTAssertTrue(app.textViews["Message"].waitForExistence(timeout: drawn))
        ask("What can you use without asking me?", in: app)
        let answer = app.showing("I can read your mail and your events")
        XCTAssertTrue(answer.waitForExistence(timeout: drawn), "No answer over the box")
        app.buttons["Close"].firstMatch.click()
        XCTAssertTrue(answer.waitForNonExistence(timeout: drawn))
        XCTAssertTrue(app.textViews["Message"].exists)
    }

    @MainActor private func ask(_ words: String, in app: XCUIApplication) {
        let box = app.textViews["Message"]
        box.click()
        box.typeText(words)
        app.buttons["Send"].click()
    }

    @MainActor func testAnAccountCanBeDisconnectedBeforeItIsAllowed() throws {
        let app = launched(on: "Connector.slackChoose")
        XCTAssertTrue(app.buttons["Allow"].waitForExistence(timeout: drawn))
        let disconnect = app.buttons["Disconnect"]
        XCTAssertTrue(disconnect.exists, "No way out before Allow")
        disconnect.click()
        // The question's own two buttons. While it is open, macOS tells of
        // nothing behind it, "Allow" and the page's "Disconnect" included.
        XCTAssertTrue(app.buttons["Cancel"].waitForExistence(timeout: drawn), "No question")
        XCTAssertTrue(app.buttons["Disconnect"].exists)
    }

    @MainActor func testAnAccountsMarkOpensItsIconsAndEscapeClosesThem() throws {
        let app = launched(on: "Connector.gmailWork")
        let mark = app.buttons["Change icon"]
        XCTAssertTrue(mark.waitForExistence(timeout: drawn), "The mark can't be pressed")
        mark.click()
        let briefcase = app.buttons["Briefcase"]
        XCTAssertTrue(briefcase.waitForExistence(timeout: drawn), "No icons under the mark")
        XCTAssertTrue(briefcase.isHittable && app.buttons["Lamp"].isHittable)
        XCTAssertTrue(app.buttons["Teal"].isHittable, "No colours under the icons")
        // It has its letter already.
        XCTAssertFalse(app.buttons["Use letter"].isEnabled)
        app.typeKey(.escape, modifierFlags: [])
        XCTAssertTrue(briefcase.waitForNonExistence(timeout: drawn), "Escape leaves it open")
    }

    @MainActor func testAnAppIsConnectedInTheCardOfTheChatThatNeedsIt() throws {
        let app = launched(on: "ChatAsk.connect")
        let connect = app.buttons["Connect Notion"]
        XCTAssertTrue(connect.waitForExistence(timeout: drawn))
        XCTAssertTrue(app.buttons["Not now"].exists)
        connect.click()
        let signIn = app.buttons["Sign in with Notion"]
        XCTAssertTrue(signIn.waitForExistence(timeout: drawn), "The card opens no sign-in")
        XCTAssertTrue(connect.waitForNonExistence(timeout: drawn))
        app.links["Cancel"].click()
        XCTAssertTrue(connect.waitForExistence(timeout: drawn), "Cancel does not close the steps")
    }

    /// The steps are taller than the card was, so the page has to come up by
    /// itself for the last of them to stand above the message box.
    @MainActor func testTheStepsOnAJobsPageOpenInFullView() throws {
        let app = launched(on: "Job.connect")
        let connect = app.buttons["Connect"]
        XCTAssertTrue(connect.waitForExistence(timeout: drawn))
        connect.click()
        let cancel = app.links["Cancel"]
        XCTAssertTrue(cancel.waitForExistence(timeout: drawn), "The card opens no steps")
        let box = app.textViews["Message"]
        XCTAssertTrue(box.exists)
        // The room in the box above its line of text, and the band over it in
        // which the page fades out. On a screen as small as GitHub's Mac has,
        // the steps are a few points taller than the page: it stops with the
        // first step at its top, and the foot of "Cancel" reaches the faint
        // edge of that band. So the middle of the word is what must be clear.
        let foot: CGFloat = 60
        var isClear: Bool { cancel.frame.midY <= box.frame.minY - foot }
        // The page comes up a moment after the steps are drawn.
        for _ in 0..<10 where !isClear {
            RunLoop.current.run(until: Date().addingTimeInterval(0.5))
        }
        let picture = XCTAttachment(screenshot: app.windows.firstMatch.screenshot())
        picture.name = "job_connect_steps"
        picture.lifetime = .keepAlways
        add(picture)
        XCTAssertTrue(isClear, "Cancel lies under the fade above the message box")
    }

    @MainActor func testAClickIntoEachFieldForGmailLetsItBeTyped() throws {
        let app = launched(on: "AddAccount.gmail")
        clickAndType("made-up-client", into: app.textFields["Client ID"], of: app)
        // While the first field has the keyboard, and in the second's box
        // above the line of text, which is all the Mac's own field takes up.
        // The secret must not land in the first field, in plain sight.
        let secret = app.secureTextFields["Client secret"]
        secret.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0))
            .withOffset(CGVector(dx: 0, dy: -6)).click()
        type("made-up-secret", reaching: secret, of: app)
    }

    @MainActor func testAClickIntoTheFieldForSlackLetsItBeTyped() throws {
        let app = launched(on: "AddAccount.slack")
        clickAndType("made-up-client", into: app.textFields["Client ID"], of: app)
    }

    @MainActor func testAClickIntoTheFieldForGitHubLetsItBeTyped() throws {
        let app = launched(on: "AddAccount.github")
        clickAndType("made-up-token", into: app.secureTextFields["Token"], of: app)
    }

    /// Clicks the middle of the field, then types. The click is made at its
    /// place on the screen, as the owner's is: the test runner calls a field
    /// in a box that takes clicks "not hittable", and refuses to click the
    /// field itself without trying.
    @MainActor private func clickAndType(
        _ text: String, into field: XCUIElement, of app: XCUIApplication
    ) {
        XCTAssertTrue(field.waitForExistence(timeout: drawn))
        field.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.5)).click()
        type(text, reaching: field, of: app)
    }

    /// Types, and waits for the field to hold as many letters. A secret's
    /// field shows a dot for each, so the letters are not compared.
    @MainActor private func type(
        _ text: String, reaching field: XCUIElement, of app: XCUIApplication
    ) {
        // To the app, not to the field, which would fail with no word on
        // where the keys went.
        app.typeText(text)
        let typed = XCTNSPredicateExpectation(
            predicate: NSPredicate(format: "value.length == %d", text.count), object: field)
        XCTAssertEqual(
            XCTWaiter.wait(for: [typed], timeout: drawn), .completed,
            "What is typed after a click into the field does not reach it")
    }

    @MainActor private func launched(on screen: String) -> XCUIApplication {
        let app = XCUIApplication()
        app.launchArguments = [
            "--fixture", screens.appendingPathComponent(screen + ".json").path,
            // macOS keeps no window state from an earlier run of the test.
            "-ApplePersistenceIgnoreState", "YES",
        ]
        app.launch()
        return app
    }
}
