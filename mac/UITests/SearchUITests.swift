// The search page takes the owner's keys as it opens: pressing Search in the
// side menu and typing straight away puts the words in its field.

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
            "--fixture", screens.appendingPathComponent("ChatDelete.json").path,
            // macOS keeps no window state from an earlier run of the test.
            "-ApplePersistenceIgnoreState", "YES",
        ]
        app.launch()
        let search = app.buttons["Search"]
        XCTAssertTrue(search.waitForExistence(timeout: drawn))
        search.click()
        let field = app.textFields["Search"]
        XCTAssertTrue(field.waitForExistence(timeout: drawn))
        // No click on the field: the keys go wherever the focus is.
        app.typeText("lisbon")
        let typed = NSPredicate(format: "value == 'lisbon'")
        expectation(for: typed, evaluatedWith: field)
        waitForExpectations(timeout: drawn)
    }
}
