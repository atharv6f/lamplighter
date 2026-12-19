// The states nobody drew that need a press in flight, which a picture from a
// store alone cannot show: the trial app is started on each state's fixture
// through the scripted link, driven to the state, and a picture of its window
// is kept with the test's results. The side menu draws chats only once a chat
// can open, so the states of the chats' read (loading, failed, an empty
// folder) are driven here when the views of chats are built; until then
// their fixtures are played by the fixtures' own tests.

import XCTest

/// The states' fixtures in the checkout, beside this test's folder.
private let states = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent()  // UITests
    .deletingLastPathComponent()
    .appendingPathComponent("Fixtures/states")

final class StatesUITests: XCTestCase {
    /// How long the test waits for the app to draw what it waits for.
    private let drawn: TimeInterval = 30
    /// A start with no answer is not confirmed after the link's 30 seconds.
    private let notConfirmed: TimeInterval = 60

    @MainActor func testARefusedStartShowsTheServicesWords() {
        let app = launched(on: "act_refused")
        send("Plan the made-up trip to the coast", in: app)
        let words = app.showing("A fixed rule stops new chats")
        XCTAssertTrue(words.waitForExistence(timeout: drawn))
        keepPicture(of: app, named: "act_refused")
    }

    @MainActor func testAStartWithNoAnswerIsNotConfirmed() {
        let app = launched(on: "act_not_confirmed")
        send("Plan the made-up trip to the coast", in: app)
        // At once, the composer says the message is on its way.
        XCTAssertTrue(app.showing("Sending your message").waitForExistence(timeout: drawn))
        XCTAssertTrue(
            app.showing("Lamplighter did not answer").waitForExistence(timeout: notConfirmed))
        XCTAssertTrue(app.showing("See what was saved").exists)
        keepPicture(of: app, named: "act_not_confirmed")
    }

    @MainActor private func launched(on state: String) -> XCUIApplication {
        let app = XCUIApplication()
        app.launchArguments = [
            "--fixture", states.appendingPathComponent(state + ".json").path,
            // macOS keeps no window state from an earlier run of the test.
            "-ApplePersistenceIgnoreState", "YES",
        ]
        app.launch()
        return app
    }

    /// Types the first message into the home page's composer and sends it.
    @MainActor private func send(_ text: String, in app: XCUIApplication) {
        let message = app.textViews["Message"]
        XCTAssertTrue(message.waitForExistence(timeout: drawn))
        message.click()
        message.typeText(text)
        app.buttons["Send"].click()
    }

    /// Keeps a picture of the window with the results, under the state's
    /// name, whether the test passed or not.
    @MainActor private func keepPicture(of app: XCUIApplication, named name: String) {
        let picture = XCTAttachment(screenshot: app.windows.firstMatch.screenshot())
        picture.name = name
        picture.lifetime = .keepAlways
        add(picture)
    }
}
