// The states nobody drew that need a read or a press in flight, which a
// picture from a store alone cannot show: the trial app is started on each
// state's fixture through the scripted link, driven to the state, and a
// picture of its window is kept with the test's results.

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

    @MainActor func testChatsLoadingSayNothingYet() {
        let app = launched(on: "loading")
        XCTAssertTrue(app.staticTexts["Chats"].waitForExistence(timeout: drawn))
        XCTAssertFalse(showing("No chats yet", in: app).exists)
        keepPicture(of: app, named: "loading")
    }

    @MainActor func testChatsThatCouldNotBeReadOfferTryAgain() {
        let app = launched(on: "read_failed")
        XCTAssertTrue(showing("This could not be read", in: app).waitForExistence(timeout: drawn))
        XCTAssertTrue(app.buttons["Try again"].exists)
        keepPicture(of: app, named: "read_failed")
    }

    @MainActor func testAnOpenFolderWithNoChatsSaysSo() {
        let app = launched(on: "empty_list")
        let garden = showing("Garden", in: app)
        XCTAssertTrue(garden.waitForExistence(timeout: drawn))
        garden.click()
        XCTAssertTrue(showing("No chats yet", in: app).waitForExistence(timeout: drawn))
        keepPicture(of: app, named: "empty_list")
    }

    @MainActor func testARefusedStartShowsTheServicesWords() {
        let app = launched(on: "act_refused")
        send("Plan the made-up trip to the coast", in: app)
        let words = showing("A fixed rule stops new chats", in: app)
        XCTAssertTrue(words.waitForExistence(timeout: drawn))
        keepPicture(of: app, named: "act_refused")
    }

    @MainActor func testAStartWithNoAnswerIsNotConfirmed() {
        let app = launched(on: "act_not_confirmed")
        send("Plan the made-up trip to the coast", in: app)
        XCTAssertTrue(showing("Not confirmed", in: app).waitForExistence(timeout: notConfirmed))
        XCTAssertTrue(app.buttons["See what was saved"].exists)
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

    /// Whatever shows the words, as a label or as a text view's value.
    @MainActor private func showing(_ words: String, in app: XCUIApplication) -> XCUIElement {
        app.descendants(matching: .any).matching(
            NSPredicate(format: "label BEGINSWITH %@ OR value BEGINSWITH %@", words, words)
        ).firstMatch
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
