// The trial app's own test aids, driven as computer use will drive them: one
// start on a folder of fixtures steps from one to the next with Command-]
// and back with Command-[, the window's title naming the one shown, and the
// Window Size menu sets the window to a size of the deep UI test, stopping at
// the window's least size. The window opens no smaller than that least size.

import XCTest

/// The states' fixtures in the checkout, beside this test's folder. Their
/// names in order start "act_not_confirmed", "act_refused".
private let states = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent()  // UITests
    .deletingLastPathComponent()
    .appendingPathComponent("Fixtures/states")

final class FixtureStepperUITests: XCTestCase {
    /// How long the test waits for the app to draw what it waits for.
    private let drawn: TimeInterval = 30

    @MainActor func testOneStartStepsThroughAFolderOfFixtures() {
        let app = launched()
        let window = app.windows.firstMatch
        XCTAssertTrue(titled(window, "Lamplighter Trial: act_not_confirmed"))

        app.typeKey("]", modifierFlags: .command)
        XCTAssertTrue(titled(window, "Lamplighter Trial: act_refused"))

        app.typeKey("[", modifierFlags: .command)
        XCTAssertTrue(titled(window, "Lamplighter Trial: act_not_confirmed"))

        // From the first, Previous goes round to the last, in name order.
        app.typeKey("[", modifierFlags: .command)
        XCTAssertTrue(titled(window, "Lamplighter Trial: state_not_known"))

        // Reload draws the same fixture afresh.
        app.typeKey("r", modifierFlags: .command)
        XCTAssertTrue(titled(window, "Lamplighter Trial: state_not_known"))
    }

    @MainActor func testTheWindowSizeMenuSetsTheSizesOfTheUITest() {
        let app = launched()
        let window = app.windows.firstMatch
        XCTAssertTrue(window.waitForExistence(timeout: drawn))

        choose("1280 × 800: a common laptop window", in: app)
        XCTAssertEqual(window.frame.width, 1280)

        choose("1000 × 640: the least size", in: app)
        XCTAssertEqual(window.frame.width, 1000)
    }

    @MainActor func testTheWindowOpensNoSmallerThanTheLeastSize() {
        let app = launched()
        let window = app.windows.firstMatch
        XCTAssertTrue(window.waitForExistence(timeout: drawn))
        // The least size the Window Size menu names: 1000 × 640.
        XCTAssertGreaterThanOrEqual(window.frame.width, 1000)
        XCTAssertGreaterThanOrEqual(window.frame.height, 640)
    }

    @MainActor private func launched() -> XCUIApplication {
        let app = XCUIApplication()
        app.launchArguments = [
            "--fixtures", states.path,
            // macOS keeps no window state from an earlier run of the test.
            "-ApplePersistenceIgnoreState", "YES",
        ]
        app.launch()
        return app
    }

    /// Waits until the window carries the title, as the title changes once
    /// the next fixture is drawn.
    @MainActor private func titled(_ window: XCUIElement, _ title: String) -> Bool {
        let named = NSPredicate(format: "title == %@", title)
        let wait = XCTNSPredicateExpectation(predicate: named, object: window)
        return XCTWaiter.wait(for: [wait], timeout: drawn) == .completed
    }

    /// Picks an item from the menu bar's Window Size menu.
    @MainActor private func choose(_ item: String, in app: XCUIApplication) {
        app.menuBars.menuBarItems["Window Size"].click()
        app.menuBars.menuItems[item].click()
    }
}
