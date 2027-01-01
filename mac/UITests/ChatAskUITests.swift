// The UI test of a question in a chat: the trial app started on the asking
// chat's fixture through the scripted link, driven as the owner would drive
// it. The chat asks to read a web page; Apple's accessibility audit finds
// nothing on the page but contrast, which the Design tests measure from the
// colours; one press on "Allow" answers it, the service's changes come
// on the stream, and the card gives way to the step it allowed, at work. In an
// email the owner can write their own words first, and take them back.

import XCTest

/// The fixtures' folder in the checkout, beside this test's folder.
private let fixtures = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent()  // UITests
    .deletingLastPathComponent()
    .appendingPathComponent("Fixtures")

final class ChatAskUITests: XCTestCase {
    /// How long the test waits for the app to draw what it waits for. It
    /// never counts time itself: each wait ends as soon as the app is there.
    private let drawn: TimeInterval = 30

    @MainActor func testOnePressAnswersAQuestionInAChat() throws {
        let app = XCUIApplication()
        let fixture = fixtures.appendingPathComponent("screens/ChatAsk.json")
        // macOS keeps no window state from an earlier run of the test.
        app.launchArguments = ["--fixture", fixture.path, "-ApplePersistenceIgnoreState", "YES"]
        app.launch()

        let allow = app.buttons["Allow"]
        XCTAssertTrue(allow.waitForExistence(timeout: drawn))
        // The card asks in the app's words, over the page the chat would read.
        XCTAssertTrue(app.showing("Open web page?").exists, "The card has no title")
        XCTAssertTrue(
            app.showing("https://larkspur.example.org/releases").exists,
            "The card names no page")

        // The chat's page is audited with the card on it: an element counts
        // when it lies within the page, right of the side menu, whose own
        // audit is elsewhere. Contrast is left to the Design tests' contrast
        // check, which reads the colours the page draws; the audit judges
        // contrast from smoothed pixels.
        let window = app.windows.firstMatch.frame
        let left = app.textViews["Message"].frame.minX - 60
        let page = CGRect(
            x: left, y: window.minY, width: window.maxX - left, height: window.height)
        try app.performAccessibilityAudit(for: .all.subtracting(.contrast)) { issue in
            guard let element = issue.element else { return false }
            return !page.contains(element.frame)
        }

        allow.click()

        // The answer is the act's; the card closes only once the stream
        // says the question has ended, and the chat then shows the step it
        // was about, running.
        XCTAssertTrue(app.showing("Reading").waitForExistence(timeout: drawn))
        XCTAssertTrue(allow.waitForNonExistence(timeout: drawn))
        XCTAssertFalse(app.buttons["Don't allow"].exists)
        let picture = XCTAttachment(screenshot: app.windows.firstMatch.screenshot())
        picture.name = "chat_question_answered"
        picture.lifetime = .keepAlways
        add(picture)
    }

    @MainActor func testTheOwnerWritesInAnEmailBeforeTheirYes() throws {
        let app = XCUIApplication()
        let fixture = fixtures.appendingPathComponent("screens/ChatAsk.email.json")
        app.launchArguments = ["--fixture", fixture.path, "-ApplePersistenceIgnoreState", "YES"]
        app.launch()

        let change = app.buttons["Edit request"]
        XCTAssertTrue(change.waitForExistence(timeout: drawn))
        change.click()
        let subject = app.textFields["Subject"]
        XCTAssertTrue(subject.waitForExistence(timeout: drawn))
        let asked = try XCTUnwrap(subject.value as? String)
        scrollItsBox(to: subject, in: app)
        subject.click()
        app.typeKey(.end, modifierFlags: [])
        app.typeText(" and Friday")
        let typed = XCTNSPredicateExpectation(
            predicate: NSPredicate(format: "value == %@", asked + " and Friday"), object: subject)
        let written = XCTWaiter.wait(for: [typed], timeout: 5) == .completed
        let picture = XCTAttachment(screenshot: app.windows.firstMatch.screenshot())
        picture.name = "email_changed_on_its_card"
        picture.lifetime = .keepAlways
        add(picture)
        // Words that went to the message box instead mean the click missed the field.
        XCTAssertTrue(
            written,
            "Subject: \(String(describing: subject.value)). Message:"
                + " \(String(describing: app.textViews["Message"].value))."
                + " Window: \(app.windows.firstMatch.frame). Field: \(subject.frame)")

        // The way back puts the model's words in place again.
        app.buttons["Discard changes"].click()
        XCTAssertTrue(subject.waitForNonExistence(timeout: drawn))
        XCTAssertTrue(change.exists)
        change.click()
        XCTAssertTrue(subject.waitForExistence(timeout: drawn))
        XCTAssertEqual(subject.value as? String, asked)
    }

    /// Scrolls the question's box until a field in it is whole in sight. In a short
    /// window the box is low, and a click on a field further down lands beside it.
    @MainActor private func scrollItsBox(to field: XCUIElement, in app: XCUIApplication) {
        let box = app.scrollViews.containing(.textField, identifier: "Subject").firstMatch
        XCTAssertTrue(box.waitForExistence(timeout: drawn))
        for _ in 0..<20 where !box.frame.contains(field.frame) {
            let down = field.frame.maxY > box.frame.maxY
            box.scroll(byDeltaX: 0, deltaY: down ? -20 : 20)
        }
        XCTAssertTrue(
            box.frame.contains(field.frame),
            "The field can't be brought into sight: \(field.frame) in \(box.frame)")
    }
}
