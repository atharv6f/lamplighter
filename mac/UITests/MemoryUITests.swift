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
        let app = launched(on: "Memory")
        let addAFact = app.buttons["Add a fact"]
        let drawnPage = addAFact.waitForExistence(timeout: drawn)
        keepAPicture(of: app, named: "memory_page")
        XCTAssertTrue(drawnPage)
        addAFact.click()
        let fact = app.textFields["The fact"]
        let found = fact.waitForExistence(timeout: drawn)
        keepAPicture(of: app, named: "memory_form_open")
        XCTAssertTrue(found)
        XCTAssertFalse(app.buttons["Add"].isEnabled)

        clickForTheKeyboard(fact, in: app)
        fact.typeText("My sister's birthday is on 4 March.")
        keepAPicture(of: app, named: "memory_fact_typed")
        XCTAssertEqual(fact.value as? String, "My sister's birthday is on 4 March.")
        // Nothing went to the search field above the list.
        XCTAssertEqual(
            app.textFields["Search what Lamplighter remembers"].value as? String, "")
        XCTAssertTrue(app.buttons["Add"].isEnabled)
    }

    @MainActor func testWordsTypedInTheSearchFieldGoThere() throws {
        let app = launched(on: "Memory")
        let search = app.textFields["Search what Lamplighter remembers"]
        XCTAssertTrue(search.waitForExistence(timeout: drawn))
        clickForTheKeyboard(search, in: app)
        search.typeText("flights")
        keepAPicture(of: app, named: "memory_search_typed")
        XCTAssertEqual(search.value as? String, "flights")
    }

    @MainActor func testAFactTypedInItsCorrectionIsKept() throws {
        let app = launched(on: "MemoryFact")
        let correctIt = app.buttons["Correct it"]
        XCTAssertTrue(correctIt.waitForExistence(timeout: drawn))
        correctIt.click()
        let fact = app.textFields["The fact as it should be"]
        XCTAssertTrue(fact.waitForExistence(timeout: drawn))
        clickForTheKeyboard(fact, in: app)
        fact.typeText(" Every day.")
        keepAPicture(of: app, named: "memory_correction_typed")
        XCTAssertTrue((fact.value as? String ?? "").hasSuffix(" Every day."))
    }

    /// A control on another page: the skill form's name field, which takes
    /// typing on the Mac by hand. If it fails here too, the trial app under
    /// the UI test gives no plain field the keyboard, and the memory page's
    /// failures above say nothing of their own.
    @MainActor func testWordsTypedInASkillsNameGoThere() throws {
        let app = launched(on: "SkillWrite")
        let name = app.textFields.firstMatch
        XCTAssertTrue(name.waitForExistence(timeout: drawn))
        clickForTheKeyboard(name, in: app)
        name.typeText("plan-trips")
        keepAPicture(of: app, named: "skill_name_typed")
        XCTAssertEqual(name.value as? String, "plan-trips")
    }

    @MainActor private func launched(on screen: String) -> XCUIApplication {
        let app = XCUIApplication()
        app.launchArguments = [
            "--fixture", screens.appendingPathComponent(screen + ".json").path,
            // macOS keeps no window state from an earlier run of the test.
            "-ApplePersistenceIgnoreState", "YES",
        ]
        app.launch()
        // A field takes the keyboard from a click only in the app in front;
        // a launched app can start behind the test runner.
        app.activate()
        return app
    }

    /// Clicks the field, then waits until the keyboard is in it: the Mac
    /// moves the keyboard to a field a moment after the click, so typing at
    /// once can find no field to type in. A field the click never reaches
    /// fails here, with a note of where the keyboard is instead.
    @MainActor private func clickForTheKeyboard(
        _ field: XCUIElement, in app: XCUIApplication
    ) {
        field.click()
        let inTheField = XCTNSPredicateExpectation(
            predicate: NSPredicate(format: "hasKeyboardFocus == true"), object: field)
        let waited = XCTWaiter().wait(for: [inTheField], timeout: 5)
        if waited != .completed { keepWhatHasTheKeyboard(in: app) }
        XCTAssertEqual(waited, .completed, "The click did not put the keyboard in the field")
    }

    /// Keeps a note of the elements that hold the keyboard, so a failure to
    /// type says where the keyboard went instead.
    @MainActor private func keepWhatHasTheKeyboard(in app: XCUIApplication) {
        let holders = app.descendants(matching: .any)
            .matching(NSPredicate(format: "hasKeyboardFocus == true"))
        let note = XCTAttachment(
            string: holders.allElementsBoundByIndex.map(\.debugDescription)
                .joined(separator: "\n\n"))
        note.name = "keyboard_holders"
        note.lifetime = .keepAlways
        add(note)
    }

    /// Keeps a picture of the window, so a failure shows what was drawn.
    @MainActor private func keepAPicture(of app: XCUIApplication, named name: String) {
        let picture = XCTAttachment(screenshot: app.windows.firstMatch.screenshot())
        picture.name = name
        picture.lifetime = .keepAlways
        add(picture)
    }
}
