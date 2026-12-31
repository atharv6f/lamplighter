// The search takes the owner's keys as it opens: typing straight away, with no
// click on the field, puts the words in it, also when it is opened again from
// the side menu. Escape and the cross close it, and the arrows and Return open
// a row with no mouse.

import XCTest

/// The screens' fixtures in the checkout, beside this test's folder.
private let screens = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent()  // UITests
    .deletingLastPathComponent()
    .appendingPathComponent("Fixtures/screens")

final class SearchUITests: XCTestCase {
    /// How long the test waits for the app to draw what it waits for.
    private let drawn: TimeInterval = 30

    /// The search open over the home page, with "phone" typed.
    @MainActor private func openSearch() -> XCUIApplication {
        let app = XCUIApplication()
        app.launchArguments = [
            // A picture's fixture opens only its own pages, so the test starts
            // on the search itself.
            "--fixture", screens.appendingPathComponent("Search.json").path,
            // macOS keeps no window state from an earlier run of the test.
            "-ApplePersistenceIgnoreState", "YES",
        ]
        app.launch()
        return app
    }

    /// The search's field, the window's only one; its name for VoiceOver is
    /// its prompt.
    @MainActor private func field(of app: XCUIApplication) -> XCUIElement {
        app.textFields.firstMatch
    }

    /// Types without a click on the field, so the keys go wherever the focus
    /// is. Taking the focus may select the words already there, so the new
    /// ones replace them or follow them; either way they reach the field.
    @MainActor private func typeUnprompted(_ words: String, in app: XCUIApplication) {
        app.typeText(words)
        let typed = NSPredicate(format: "value ENDSWITH %@", words)
        expectation(for: typed, evaluatedWith: field(of: app))
        waitForExpectations(timeout: drawn)
    }

    @MainActor func testTheFieldTakesTheKeysAsSearchOpens() throws {
        let app = openSearch()
        XCTAssertTrue(field(of: app).waitForExistence(timeout: drawn))
        typeUnprompted("lisbon", in: app)
    }

    @MainActor func testSearchClosesAndTakesTheKeysWhenItIsOpenedAgain() throws {
        let app = openSearch()
        XCTAssertTrue(field(of: app).waitForExistence(timeout: drawn))
        app.typeKey(.escape, modifierFlags: [])
        XCTAssertTrue(field(of: app).waitForNonExistence(timeout: drawn))
        app.buttons["Search"].firstMatch.click()
        XCTAssertTrue(field(of: app).waitForExistence(timeout: drawn))
        typeUnprompted("tagus", in: app)
        app.buttons["Close"].firstMatch.click()
        XCTAssertTrue(field(of: app).waitForNonExistence(timeout: drawn))
    }

    @MainActor func testCommandKOpensSearch() throws {
        let app = openSearch()
        XCTAssertTrue(field(of: app).waitForExistence(timeout: drawn))
        app.typeKey(.escape, modifierFlags: [])
        XCTAssertTrue(field(of: app).waitForNonExistence(timeout: drawn))
        app.typeKey("k", modifierFlags: .command)
        XCTAssertTrue(field(of: app).waitForExistence(timeout: drawn))
    }

    @MainActor func testTheArrowsAndReturnOpenARow() throws {
        let app = openSearch()
        XCTAssertTrue(field(of: app).waitForExistence(timeout: drawn))
        // Under "Go to" stand the pages with these letters in their name, the
        // models first and then the developer's.
        typeUnprompted("de", in: app)
        app.typeKey(.downArrow, modifierFlags: [])
        app.typeKey(.return, modifierFlags: [])
        XCTAssertTrue(app.showing("Developer").waitForExistence(timeout: drawn))
        XCTAssertFalse(app.buttons["Close"].firstMatch.exists)
    }
}
