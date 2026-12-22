// The search page takes the owner's keys as it opens: typing straight away,
// with no click on the field, puts the words in it, also when the page is
// opened from the side menu on another page.

import XCTest

/// The screens' fixtures in the checkout, beside this test's folder.
private let screens = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent()  // UITests
    .deletingLastPathComponent()
    .appendingPathComponent("Fixtures/screens")

final class SearchUITests: XCTestCase {
    /// How long the test waits for the app to draw what it waits for.
    private let drawn: TimeInterval = 30

    @MainActor func testTheFieldTakesTheKeysAsSearchOpens() throws {
        let app = XCUIApplication()
        app.launchArguments = [
            // A picture's fixture opens only its own pages, so the test starts
            // on the search page itself.
            "--fixture", screens.appendingPathComponent("Search.json").path,
            // macOS keeps no window state from an earlier run of the test.
            "-ApplePersistenceIgnoreState", "YES",
        ]
        app.launch()
        // The page's only field; its name for VoiceOver is its prompt.
        let field = app.textFields.firstMatch
        XCTAssertTrue(field.waitForExistence(timeout: drawn))
        // No click on the field: the keys go wherever the focus is. Taking
        // the focus may select the words already there, so the new ones
        // replace them or follow them; either way they reach the field.
        app.typeText("lisbon")
        let typed = NSPredicate(format: "value ENDSWITH 'lisbon'")
        expectation(for: typed, evaluatedWith: field)
        waitForExpectations(timeout: drawn)
    }

    @MainActor func testTheFieldTakesTheKeysWhenSearchIsOpenedFromAnotherPage() throws {
        let app = XCUIApplication()
        app.launchArguments = [
            "--fixture", screens.appendingPathComponent("Search.json").path,
            "-ApplePersistenceIgnoreState", "YES",
        ]
        app.launch()
        XCTAssertTrue(app.textFields.firstMatch.waitForExistence(timeout: drawn))
        // To the home page and back, by the side menu, as the owner goes.
        app.buttons["New chat"].firstMatch.click()
        XCTAssertTrue(app.textFields.firstMatch.waitForNonExistence(timeout: drawn))
        app.buttons["Search"].firstMatch.click()
        let field = app.textFields.firstMatch
        XCTAssertTrue(field.waitForExistence(timeout: drawn))
        app.typeText("tagus")
        let typed = NSPredicate(format: "value ENDSWITH 'tagus'")
        expectation(for: typed, evaluatedWith: field)
        waitForExpectations(timeout: drawn)
    }
}
