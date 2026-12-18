// The memory page's UI test: the trial app started on the page's fixture
// with "Add a fact" open, driven as the owner would drive it. A click on
// the fact's field puts the cursor there, so what is typed next is the
// fact's, and "Add" can be pressed once there is one.

import XCTest

/// The screens' fixtures in the checkout, beside this test's folder.
private let screens = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent()  // UITests
    .deletingLastPathComponent()
    .appendingPathComponent("Fixtures/screens")

final class MemoryUITests: XCTestCase {
    /// How long the test waits for the app to draw what it waits for.
    private let drawn: TimeInterval = 30

    @MainActor func testAFactTypedInItsFieldCanBeAdded() throws {
        let app = XCUIApplication()
        app.launchArguments = [
            "--fixture", screens.appendingPathComponent("Memory.adding.json").path,
            // macOS keeps no window state from an earlier run of the test.
            "-ApplePersistenceIgnoreState", "YES",
        ]
        app.launch()

        let fact = app.textFields["The fact"]
        XCTAssertTrue(fact.waitForExistence(timeout: drawn))
        // The fixture opens the form with words in it; they go first, so
        // what the field holds after is only what was typed here.
        fact.click()
        fact.typeKey("a", modifierFlags: .command)
        fact.typeKey(.delete, modifierFlags: [])
        XCTAssertFalse(app.buttons["Add"].isEnabled)

        fact.typeText("My sister's birthday is on 4 March.")
        XCTAssertEqual(fact.value as? String, "My sister's birthday is on 4 March.")
        // The search field above the list stays as it was.
        XCTAssertEqual(
            app.textFields["Search what Lamplighter remembers"].value as? String, "")
        XCTAssertTrue(app.buttons["Add"].isEnabled)
        let picture = XCTAttachment(screenshot: app.windows.firstMatch.screenshot())
        picture.name = "memory_fact_typed"
        picture.lifetime = .keepAlways
        add(picture)
    }
}
