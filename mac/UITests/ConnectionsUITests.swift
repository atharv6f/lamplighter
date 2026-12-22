// The connections pages' UI test: the trial app started on the review of a
// connector whose tools changed, through the scripted link. Approving the
// tools is answered with a challenge for the strong yes, and the page draws
// its card under the button, with the service's words and its Confirm
// button.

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
        let app = XCUIApplication()
        app.launchArguments = [
            "--fixture", screens.appendingPathComponent("ConnectorReview.json").path,
            // macOS keeps no window state from an earlier run of the test.
            "-ApplePersistenceIgnoreState", "YES",
        ]
        app.launch()
        let approve = app.buttons["Approve these tools"]
        XCTAssertTrue(approve.waitForExistence(timeout: drawn))
        approve.click()

        // A strong challenge's button says how it confirms, as in "Confirm,
        // with Touch ID", so the card's button is found by its first word.
        let confirm = app.buttons.matching(NSPredicate(format: "label BEGINSWITH 'Confirm'"))
            .firstMatch
        let carded = confirm.waitForExistence(timeout: drawn)
        let picture = XCTAttachment(screenshot: app.windows.firstMatch.screenshot())
        picture.name = "connector_approval_card"
        picture.lifetime = .keepAlways
        add(picture)
        XCTAssertTrue(carded, "No card for the challenge under Approve these tools")
        // A text's value can be styled text, which a query's predicate
        // cannot search, so each text is read here.
        let statement = app.staticTexts.allElementsBoundByIndex.first {
            String(describing: $0.value ?? "").hasPrefix("Approve Notion's tools as shown")
        }
        XCTAssertNotNil(statement, "The card does not say what is approved")
        XCTAssertTrue(app.buttons["Cancel"].exists)
    }
}
