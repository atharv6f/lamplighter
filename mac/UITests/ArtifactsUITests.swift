// The UI test of the page of all artifacts and of a job's kept page: the trial
// app started on their fixtures, driven as the owner would drive it.

import XCTest

/// The screens' fixtures in the checkout, beside this test's folder.
private let screens = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent()  // UITests
    .deletingLastPathComponent()
    .appendingPathComponent("Fixtures/screens")

final class ArtifactsUITests: XCTestCase {
    /// How long the test waits for the app to draw what it waits for.
    private let drawn: TimeInterval = 30

    @MainActor func testTheEarlierOnesOfAJobAreShownAndPutAwayAgain() throws {
        let app = launched(on: "Artifacts")
        let earlier = app.links["2 earlier"]
        XCTAssertTrue(earlier.waitForExistence(timeout: drawn))
        earlier.click()
        let hide = app.links["Hide earlier"]
        XCTAssertTrue(hide.waitForExistence(timeout: drawn))
        keepAPicture(of: app, named: "artifacts_earlier")
        hide.click()
        XCTAssertTrue(earlier.waitForExistence(timeout: drawn))
    }

    @MainActor func testAJobsPageHoldsWhatItKeepsAndOpensItWhole() throws {
        let app = launched(on: "Job.keeps")
        let open = app.links["Open"]
        XCTAssertTrue(open.waitForExistence(timeout: drawn))
        // It comes once the service has said when the page was last looked up.
        XCTAssertTrue(app.buttons["Update now"].waitForExistence(timeout: drawn))
        XCTAssertTrue(app.buttons["Earlier versions"].exists)
        // Sending it out waits until it is open.
        XCTAssertFalse(app.buttons["Send or save"].exists)
        XCTAssertTrue(app.webViews.staticTexts["Training log"].waitForExistence(timeout: drawn))
        keepAPicture(of: app, named: "job_keeps")
        open.click()
        // Whole, it is beside its chat, and can be closed.
        XCTAssertTrue(app.buttons["Close"].waitForExistence(timeout: drawn))
    }

    /// The trial app, started on the picture of a screen.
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

    /// Keeps a picture of the window with the test's result.
    @MainActor private func keepAPicture(of app: XCUIApplication, named name: String) {
        let picture = XCTAttachment(screenshot: app.windows.firstMatch.screenshot())
        picture.name = name
        picture.lifetime = .keepAlways
        add(picture)
    }
}
