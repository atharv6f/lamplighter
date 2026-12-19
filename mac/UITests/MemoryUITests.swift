// The memory page's UI test: the trial app started on the page's fixture,
// driven as the owner would drive it. "Add a fact" opens the form, whose
// field VoiceOver finds by its name, and "Add" waits for a fact. Typing in
// the field is not driven here: on the Mac the UI test runs on, a click put
// the keyboard in no plain field at all, on this page or any other, while
// the same fields take typing by hand.

import XCTest

/// The screens' fixtures in the checkout, beside this test's folder.
private let screens = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent()  // UITests
    .deletingLastPathComponent()
    .appendingPathComponent("Fixtures/screens")

final class MemoryUITests: XCTestCase {
    /// How long the test waits for the app to draw what it waits for.
    private let drawn: TimeInterval = 30

    @MainActor func testTheFactFieldIsNamedAndAddWaitsForAFact() throws {
        let app = launched(on: "Memory")
        let addAFact = app.buttons["Add a fact"]
        XCTAssertTrue(addAFact.waitForExistence(timeout: drawn))
        addAFact.click()
        let fact = app.textFields["The fact"]
        let found = fact.waitForExistence(timeout: drawn)
        keepAPicture(of: app, named: "memory_form_open")
        XCTAssertTrue(found)
        XCTAssertFalse(app.buttons["Add"].isEnabled)
        XCTAssertTrue(app.textFields["Search what Lamplighter remembers"].exists)
    }

    @MainActor func testTheCorrectionFieldIsNamed() throws {
        let app = launched(on: "MemoryFact")
        let correctIt = app.buttons["Correct it"]
        XCTAssertTrue(correctIt.waitForExistence(timeout: drawn))
        correctIt.click()
        XCTAssertTrue(app.textFields["The fact as it should be"].waitForExistence(timeout: drawn))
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

    /// Keeps a picture of the window, so a failure shows what was drawn.
    @MainActor private func keepAPicture(of app: XCUIApplication, named name: String) {
        let picture = XCTAttachment(screenshot: app.windows.firstMatch.screenshot())
        picture.name = name
        picture.lifetime = .keepAlways
        add(picture)
    }
}
