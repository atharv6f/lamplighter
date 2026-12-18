// The memory page's UI test: the trial app started on the page's fixture,
// driven as the owner would drive it: "Add a fact" opens the form. A click on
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
            "--fixture", screens.appendingPathComponent("Memory.json").path,
            // macOS keeps no window state from an earlier run of the test.
            "-ApplePersistenceIgnoreState", "YES",
        ]
        app.launch()

        let addAFact = app.buttons["Add a fact"]
        let drawnPage = addAFact.waitForExistence(timeout: drawn)
        keepAPicture(of: app, named: "memory_page")
        XCTAssertTrue(drawnPage)
        addAFact.click()
        let fact = app.textFields["The fact"]
        let found = fact.waitForExistence(timeout: drawn)
        keepAPicture(of: app, named: "memory_form_open")
        if !found {
            // The elements the app shows, so a failure says what it offered
            // in place of the field.
            let tree = XCTAttachment(string: app.debugDescription)
            tree.name = "memory_form_elements"
            tree.lifetime = .keepAlways
            add(tree)
        }
        XCTAssertTrue(found)
        XCTAssertFalse(app.buttons["Add"].isEnabled)

        fact.click()
        fact.typeText("My sister's birthday is on 4 March.")
        keepAPicture(of: app, named: "memory_fact_typed")
        XCTAssertEqual(fact.value as? String, "My sister's birthday is on 4 March.")
        // Nothing went to the search field above the list.
        XCTAssertEqual(
            app.textFields["Search what Lamplighter remembers"].value as? String, "")
        XCTAssertTrue(app.buttons["Add"].isEnabled)
    }

    /// Keeps a picture of the window, so a failure shows what was drawn.
    @MainActor private func keepAPicture(of app: XCUIApplication, named name: String) {
        let picture = XCTAttachment(screenshot: app.windows.firstMatch.screenshot())
        picture.name = name
        picture.lifetime = .keepAlways
        add(picture)
    }
}
