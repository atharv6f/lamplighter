// The memory page's UI test: the trial app started on the page's fixtures,
// driven as the owner would drive it. A press on a fact opens it in its place,
// "Forget" leaves "Undo" there, the search narrows the list, and "Change" opens
// a field that VoiceOver finds by its name, that takes the keys typed as it
// opens and that Escape closes. A fault on "Save" is said under it.

import XCTest

/// The screens' fixtures in the checkout, beside this test's folder.
private let screens = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent()  // UITests
    .deletingLastPathComponent()
    .appendingPathComponent("Fixtures/screens")

final class MemoryUITests: XCTestCase {
    /// How long the test waits for the app to draw what it waits for.
    private let drawn: TimeInterval = 30

    @MainActor func testAPressOpensAFactInItsPlaceAndASecondClosesIt() throws {
        let app = launched(on: "MemoryFact")
        XCTAssertTrue(app.buttons["Forget"].waitForExistence(timeout: drawn))
        XCTAssertTrue(app.links["From Flights to Porto, November 3"].exists)
        let fact = app.buttons["Prefers early flights."]
        fact.click()
        XCTAssertTrue(app.buttons["Forget"].waitForNonExistence(timeout: drawn))
        fact.click()
        XCTAssertTrue(app.buttons["Forget"].waitForExistence(timeout: drawn))
    }

    @MainActor func testForgetLeavesUndoInTheFactsPlaceAndUndoBringsItBack() throws {
        let app = launched(on: "Memory.open")
        let forget = app.buttons["Forget"]
        XCTAssertTrue(forget.waitForExistence(timeout: drawn))
        forget.click()
        let undo = app.buttons["Undo"]
        let offered = undo.waitForExistence(timeout: drawn)
        keepAPicture(of: app, named: "memory_forgotten")
        XCTAssertTrue(offered)
        XCTAssertFalse(app.buttons["Prefers early flights."].exists)
        undo.click()
        XCTAssertTrue(app.buttons["Prefers early flights."].waitForExistence(timeout: drawn))
        XCTAssertFalse(undo.exists)
    }

    @MainActor func testTheSearchNarrowsTheListAndEscapeShowsItAll() throws {
        let app = launched(on: "Memory")
        let search = app.textFields["Search your facts"]
        XCTAssertTrue(search.waitForExistence(timeout: drawn))
        search.click()
        app.typeText("launch")
        let vegetarian = app.buttons["Sam is vegetarian., Still true?"]
        let narrowed = vegetarian.waitForNonExistence(timeout: drawn)
        keepAPicture(of: app, named: "memory_search")
        XCTAssertTrue(narrowed)
        XCTAssertTrue(app.buttons["Larkspur's launch is on January 19."].exists)
        app.typeKey(.escape, modifierFlags: [])
        XCTAssertTrue(vegetarian.waitForExistence(timeout: drawn))
    }

    @MainActor func testTheCorrectionTakesTheKeysAsItOpensAndEscapeClosesIt() throws {
        let app = launched(on: "MemoryFact")
        let change = app.buttons["Change"]
        XCTAssertTrue(change.waitForExistence(timeout: drawn))
        change.click()
        let fact = app.textFields["The fact as it should be"]
        XCTAssertTrue(fact.waitForExistence(timeout: drawn))
        XCTAssertFalse(app.buttons["Save"].isEnabled)
        // No click on the field: the keys go wherever the focus is, so they
        // reach the field only if it took the keyboard as it opened.
        app.typeText("Ines")
        let typed = XCTNSPredicateExpectation(
            predicate: NSPredicate(format: "value CONTAINS 'Ines'"), object: fact)
        let took = XCTWaiter.wait(for: [typed], timeout: drawn) == .completed
        keepAPicture(of: app, named: "memory_correction_focus")
        XCTAssertTrue(took, "The keys typed as the field opens do not reach it")
        app.typeKey(.escape, modifierFlags: [])
        XCTAssertTrue(fact.waitForNonExistence(timeout: drawn), "Escape left the field open")
    }

    @MainActor func testAFaultOnSaveIsSaidUnderSave() throws {
        // The fixture's link answers the save with the service's fault.
        let app = launched(on: "MemoryFact")
        let change = app.buttons["Change"]
        XCTAssertTrue(change.waitForExistence(timeout: drawn))
        change.click()
        let fact = app.textFields["The fact as it should be"]
        XCTAssertTrue(fact.waitForExistence(timeout: drawn), "Change opened no field")
        fact.click()
        app.typeText("Ines")
        let save = app.buttons["Save"]
        XCTAssertTrue(save.isEnabled, "Save is off after typing")
        save.click()
        let said = waitForText(startingWith: "Lamplighter hit a fault.", in: app)
        keepAPicture(of: app, named: "memory_save_fault")
        let line = try XCTUnwrap(said, "No line under Save says the service hit a fault")
        XCTAssertTrue(line.isHittable, "The fault line is out of view")
        XCTAssertNotNil(text(startingWith: "The service hit a fault while saving.", in: app))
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
