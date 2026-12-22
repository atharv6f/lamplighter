// The name and the lamp at the top of the side menu are one button for
// VoiceOver and Voice Control, read as the name and the line under it, so
// they can press it as the pointer does. Made one element with its children
// hidden, it was read but had no press.

import XCTest

/// The screens' fixtures in the checkout, beside this test's folder.
private let screens = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent()  // UITests
    .deletingLastPathComponent()
    .appendingPathComponent("Fixtures/screens")

final class SideBrandUITests: XCTestCase {
    /// How long the test waits for the app to draw what it waits for.
    private let drawn: TimeInterval = 30

    @MainActor func testTheBrandIsAButtonForVoiceOver() throws {
        let app = XCUIApplication()
        app.launchArguments = [
            "--fixture", screens.appendingPathComponent("Main.json").path,
            // macOS keeps no window state from an earlier run of the test.
            "-ApplePersistenceIgnoreState", "YES",
        ]
        app.launch()
        let brand = app.buttons.matching(
            NSPredicate(format: "label BEGINSWITH %@", "Lamplighter. ")
        ).firstMatch
        XCTAssertTrue(brand.waitForExistence(timeout: drawn))
        XCTAssertTrue(brand.isEnabled)
    }
}
