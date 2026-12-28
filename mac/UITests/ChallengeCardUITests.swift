// The UI test: the trial app started on a fixture through the scripted link,
// driven as the owner would drive it. Starting a chat is answered with a
// challenge, whose card is kept as a picture; a key pressed on the new card
// sends nothing, before the card's second and after; Apple's accessibility
// audit finds nothing on the card but contrast, which the Design tests
// measure from the colours; and a click on "Confirm" starts the chat.

import XCTest

/// The fixtures' folder in the checkout, beside this test's folder.
private let fixtures = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent()  // UITests
    .deletingLastPathComponent()
    .appendingPathComponent("Fixtures")

final class ChallengeCardUITests: XCTestCase {
    /// How long the test waits for the app to draw what it waits for. It
    /// never counts time itself: each wait ends as soon as the app is there.
    private let drawn: TimeInterval = 30
    /// The room between the card's edge and its first line, and a little
    /// more.
    private let cardPadding: CGFloat = 40

    @MainActor func testKeysOnANewChallengeCardSendNothing() throws {
        let app = XCUIApplication()
        let fixture = fixtures.appendingPathComponent("states/challenge_card.json")
        // macOS keeps no window state from an earlier run of the test.
        app.launchArguments = ["--fixture", fixture.path, "-ApplePersistenceIgnoreState", "YES"]
        app.launch()

        let message = app.textViews["Message"]
        XCTAssertTrue(message.waitForExistence(timeout: drawn))
        message.click()
        message.typeText("Plan the made-up trip to the coast")
        app.buttons["Send"].click()

        let confirm = app.buttons["Confirm"]
        XCTAssertTrue(confirm.waitForExistence(timeout: drawn))
        scrollToSee(confirm, in: app)
        let picture = XCTAttachment(screenshot: app.windows.firstMatch.screenshot())
        picture.name = "challenge_card"
        picture.lifetime = .keepAlways
        add(picture)
        pressReturnAndSpace(in: app)
        XCTAssertTrue(confirm.exists, "A key confirmed the challenge before its second")

        // The test waits for the card to take a press; it never counts the
        // second itself.
        let enabled = expectation(
            for: NSPredicate(format: "isEnabled == true"), evaluatedWith: confirm)
        wait(for: [enabled], timeout: drawn)
        pressReturnAndSpace(in: app)
        XCTAssertTrue(confirm.exists, "A key confirmed the challenge")

        // The card is audited here. What the rest of the page and macOS
        // draw around it is left to the audits of those parts. The card
        // starts at its first line and is as wide as the composer above it,
        // whose send button sits at its right edge.
        let heading = try XCTUnwrap(
            text(startingWith: "Start a chat with this first message:", in: app))
        let card = CGRect(
            x: heading.frame.minX - cardPadding, y: heading.frame.minY - cardPadding,
            width: app.buttons["Send"].frame.maxX - heading.frame.minX + 2 * cardPadding,
            height: .greatestFiniteMagnitude)
        // Contrast is left to the Design tests' contrast check, which reads
        // the colours the card draws. The audit judges contrast from the drawn
        // pixels and flags the card's 14-point lines, whose pixels are exactly
        // the quieter ink on white, more than seven times the contrast asked.
        try app.performAccessibilityAudit(for: .all.subtracting(.contrast)) { issue in
            guard let element = issue.element else { return false }
            // Only what lies whole in the card is the card's: the middle of
            // the window itself may lie in it too.
            return !card.contains(element.frame)
        }

        confirm.click()
        XCTAssertTrue(confirm.waitForNonExistence(timeout: drawn))
    }

    /// Scrolls the home page until the element can be clicked: the card sits
    /// under the composer, below the bottom of a small screen.
    @MainActor private func scrollToSee(_ element: XCUIElement, in app: XCUIApplication) {
        // The page is the scroll view across whose width the element sits;
        // the side menu's is beside it.
        let page = app.scrollViews.allElementsBoundByIndex.first {
            $0.frame.minX <= element.frame.midX && element.frame.midX <= $0.frame.maxX
        }
        for _ in 0..<20 where !element.isHittable {
            page?.scroll(byDeltaX: 0, deltaY: -100)
        }
        XCTAssertTrue(element.isHittable, "The card could not be scrolled into sight")
    }

    /// The text on the window whose value starts with the words. A text's
    /// value can be styled text, which a query's predicate cannot search,
    /// so each text is read here.
    @MainActor private func text(startingWith words: String, in app: XCUIApplication)
        -> XCUIElement?
    {
        app.staticTexts.allElementsBoundByIndex.first {
            String(describing: $0.value ?? "").hasPrefix(words)
        }
    }

    /// Return, then Space, on whatever has the keyboard.
    @MainActor private func pressReturnAndSpace(in app: XCUIApplication) {
        app.typeKey(.return, modifierFlags: [])
        app.typeKey(.space, modifierFlags: [])
    }
}
