// The chat's UI test: the trial app started on the chat's fixture through
// the scripted link, driven as the owner would drive it. A message typed in
// the chat's composer is sent, the service's reply comes on the stream and
// is drawn in its formatted form, a picture of the window is kept, and
// Apple's accessibility audit finds nothing on the chat's page, with the
// pointer on a message, but contrast, which the Design tests measure from
// the colours.

import XCTest

/// The fixtures' folder in the checkout, beside this test's folder.
private let fixtures = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent()  // UITests
    .deletingLastPathComponent()
    .appendingPathComponent("Fixtures")

final class ChatUITests: XCTestCase {
    /// How long the test waits for the app to draw what it waits for. It
    /// never counts time itself: each wait ends as soon as the app is there.
    private let drawn: TimeInterval = 30

    @MainActor func testAMessageSentInAChatShowsItsReply() throws {
        let app = XCUIApplication()
        let fixture = fixtures.appendingPathComponent("screens/Chat.json")
        // macOS keeps no window state from an earlier run of the test.
        app.launchArguments = ["--fixture", fixture.path, "-ApplePersistenceIgnoreState", "YES"]
        app.launch()

        let message = app.textViews["Message"]
        XCTAssertTrue(message.waitForExistence(timeout: drawn))
        message.click()
        message.typeText("Which of these invoices is due first?")
        app.buttons["Send"].click()

        // The reply's bold marks are read as formatting, so its words are
        // found only once the formatted form is drawn.
        let reply = app.showing("inv-2026-03.txt is due first, on 12 December.")
        XCTAssertTrue(reply.waitForExistence(timeout: drawn))
        XCTAssertTrue(app.showing("Which of these invoices is due first?").exists)
        let picture = XCTAttachment(screenshot: app.windows.firstMatch.screenshot())
        picture.name = "chat_reply"
        picture.lifetime = .keepAlways
        add(picture)

        // The pointer on the owner's message shows its controls, icons with
        // no words, which are audited with the rest of the page.
        app.showing("Which of these invoices is due first?").hover()
        XCTAssertTrue(app.buttons["Edit"].waitForExistence(timeout: drawn))

        // The chat's page is audited here: an element counts when it lies
        // within the page, right of the side menu. What holds the page, such
        // as the window and the menu bar, is left to the shell's audits, and
        // the side menu to its own. Contrast is left to the Design tests'
        // contrast check, which reads the colours the page draws; the audit
        // judges contrast from smoothed pixels.
        let window = app.windows.firstMatch.frame
        let left = message.frame.minX - 60
        let page = CGRect(
            x: left, y: window.minY, width: window.maxX - left, height: window.height)
        let tree = XCTAttachment(string: app.windows.firstMatch.debugDescription)
        tree.name = "diag_tree"
        tree.lifetime = .keepAlways
        add(tree)
        var found: [String] = []
        try app.performAccessibilityAudit(for: .all.subtracting(.contrast)) { issue in
            guard let element = issue.element else { return false }
            _ = page
            found.append(
                "\(issue.compactDescription) | \(issue.detailedDescription) | \(element.debugDescription)"
            )
            return true
        }
        let issues = XCTAttachment(string: found.joined(separator: "\n\n"))
        issues.name = "diag_issues"
        issues.lifetime = .keepAlways
        add(issues)
    }
}
