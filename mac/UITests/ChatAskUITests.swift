// The UI test of a question in a chat: the trial app started on the asking
// chat's fixture through the scripted link, driven as the owner would drive
// it. The chat asks to read a web page; Apple's accessibility audit finds
// nothing on the page but contrast, which the Design tests measure from the
// colours; one press on "Allow once" answers it, the service's changes come
// on the stream, and the card gives way to the line that says the owner
// said yes.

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

        let allow = app.buttons["Allow once"]
        XCTAssertTrue(allow.waitForExistence(timeout: drawn))
        // The card asks in the app's words, then names the page the chat
        // would read.
        XCTAssertTrue(
            app.showing("Read this web page? https://larkspur.example.org/releases").exists,
            "The card shows no question")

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
        // says the question has ended, and the chat then shows the answer
        // in its own line.
        XCTAssertTrue(app.showing("You said yes").waitForExistence(timeout: drawn))
        XCTAssertTrue(allow.waitForNonExistence(timeout: drawn))
        XCTAssertFalse(app.buttons["Don't allow"].exists)
        let picture = XCTAttachment(screenshot: app.windows.firstMatch.screenshot())
        picture.name = "chat_question_answered"
        picture.lifetime = .keepAlways
        add(picture)
    }
}
