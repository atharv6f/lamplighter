// The UI test: the trial app started on a fixture through the scripted link,
// driven as the owner would drive it. Starting a chat is answered with a
// challenge, whose card is kept as a picture; a key pressed on the new card
// sends nothing, before the card's
// second and after; Apple's accessibility audit finds nothing on the card's
// page; and a click on "Confirm" starts the chat.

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

    @MainActor func testKeysOnANewChallengeCardSendNothing() throws {
        let app = XCUIApplication()
        let fixture = fixtures.appendingPathComponent("states/challenge_card.json")
        app.launchArguments = ["--fixture", fixture.path]
        app.launch()

        let message = app.textViews["Message"]
        XCTAssertTrue(message.waitForExistence(timeout: drawn))
        message.click()
        message.typeText("Plan the made-up trip to the coast")
        app.buttons["Send"].click()

        let confirm = app.buttons["Confirm"]
        XCTAssertTrue(confirm.waitForExistence(timeout: drawn))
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

        try app.performAccessibilityAudit()

        confirm.click()
        XCTAssertTrue(confirm.waitForNonExistence(timeout: drawn))
    }

    /// Return, then Space, on whatever has the keyboard.
    @MainActor private func pressReturnAndSpace(in app: XCUIApplication) {
        app.typeKey(.return, modifierFlags: [])
        app.typeKey(.space, modifierFlags: [])
    }
}
