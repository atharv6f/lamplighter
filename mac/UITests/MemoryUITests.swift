// The memory page's UI test: the trial app started on the page's fixture,
// driven as the owner would drive it. "Add a fact" opens the form, whose
// field VoiceOver finds by its name and which takes the keys typed as it
// opens, and "Add" waits for a fact. Escape closes the form, as Cancel does,
// and a fault on the add is said under it.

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

    @MainActor func testTheFactFieldTakesTheKeyboardWhenTheFormOpens() throws {
        let app = launched(on: "Memory")
        let addAFact = app.buttons["Add a fact"]
        XCTAssertTrue(addAFact.waitForExistence(timeout: drawn))
        addAFact.click()
        let fact = app.textFields["The fact"]
        XCTAssertTrue(fact.waitForExistence(timeout: drawn))
        // No click on the field: the keys go wherever the focus is, so they
        // reach the field only if it took the keyboard as it opened.
        app.typeText("Ines")
        let typed = XCTNSPredicateExpectation(
            predicate: NSPredicate(format: "value ENDSWITH 'Ines'"), object: fact)
        let took = XCTWaiter.wait(for: [typed], timeout: drawn) == .completed
        keepAPicture(of: app, named: "memory_form_focus")
        XCTAssertTrue(took, "The keys typed as the form opens do not reach the fact field")
    }

    @MainActor func testEscapeClosesTheForm() throws {
        let app = launched(on: "Memory")
        let addAFact = app.buttons["Add a fact"]
        XCTAssertTrue(addAFact.waitForExistence(timeout: drawn))
        addAFact.click()
        let fact = app.textFields["The fact"]
        XCTAssertTrue(fact.waitForExistence(timeout: drawn))
        app.typeKey(.escape, modifierFlags: [])
        let closed = fact.waitForNonExistence(timeout: drawn)
        keepAPicture(of: app, named: "memory_form_escape")
        XCTAssertTrue(closed, "Escape left the form open")
    }

    @MainActor func testEscapeClosesTheCorrection() throws {
        let app = launched(on: "MemoryFact")
        let correctIt = app.buttons["Correct it"]
        XCTAssertTrue(correctIt.waitForExistence(timeout: drawn))
        correctIt.click()
        let fact = app.textFields["The fact as it should be"]
        XCTAssertTrue(fact.waitForExistence(timeout: drawn))
        app.typeKey(.escape, modifierFlags: [])
        XCTAssertTrue(fact.waitForNonExistence(timeout: drawn), "Escape left the correction open")
    }

    @MainActor func testAFaultOnAddIsSaidUnderAdd() throws {
        // The fixture's form is open with a fact typed, and its link answers
        // the add with the service's fault.
        let app = launched(on: "Memory.adding")
        let add = app.buttons["Add"]
        XCTAssertTrue(add.waitForExistence(timeout: drawn))
        add.click()
        let said = waitForText(startingWith: "Lamplighter hit a fault.", in: app)
        keepAPicture(of: app, named: "memory_add_fault")
        let line = try XCTUnwrap(said, "No line under Add says the service hit a fault")
        XCTAssertTrue(line.isHittable, "The fault line is out of view")
        XCTAssertNotNil(text(startingWith: "The service hit a fault while saving.", in: app))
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

    /// The text on the window whose value starts with the words, once it is
    /// drawn. A text's value can be styled text, which a query's predicate
    /// cannot search, so each text is read here.
    @MainActor private func waitForText(startingWith words: String, in app: XCUIApplication)
        -> XCUIElement?
    {
        let until = Date().addingTimeInterval(drawn)
        while Date() < until {
            if let found = text(startingWith: words, in: app) { return found }
            RunLoop.current.run(until: Date().addingTimeInterval(0.5))
        }
        return nil
    }

    @MainActor private func text(startingWith words: String, in app: XCUIApplication)
        -> XCUIElement?
    {
        app.staticTexts.allElementsBoundByIndex.first {
            String(describing: $0.value ?? "").hasPrefix(words)
        }
    }

    /// Keeps a picture of the window, so a failure shows what was drawn.
    @MainActor private func keepAPicture(of app: XCUIApplication, named name: String) {
        let picture = XCTAttachment(screenshot: app.windows.firstMatch.screenshot())
        picture.name = name
        picture.lifetime = .keepAlways
        add(picture)
    }
}
