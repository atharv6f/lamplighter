// The menu bar's panel, drawn by the trial app from its fixture as a walk
// draws it: Apple's accessibility audit finds nothing in it but contrast,
// which the Design tests measure from the colours. Its controls are named
// as the canvas names them, so VoiceOver says what each does.

import XCTest

/// The screens' fixtures in the checkout, beside this test's folder.
private let screens = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent()  // UITests
    .deletingLastPathComponent()
    .appendingPathComponent("Fixtures/screens")

final class MenuBarPanelUITests: XCTestCase {
    /// How long the test waits for the app to draw what it waits for.
    private let drawn: TimeInterval = 30

    @MainActor func testThePanelPassesTheAccessibilityAudit() throws {
        let app = XCUIApplication()
        app.launchArguments = [
            "--fixture", screens.appendingPathComponent("MenuBar.json").path,
            // macOS keeps no window state from an earlier run of the test.
            "-ApplePersistenceIgnoreState", "YES",
        ]
        app.launch()

        XCTAssertTrue(app.textFields["Ask Lamplighter"].waitForExistence(timeout: drawn))
        XCTAssertTrue(app.buttons["Stop"].exists)
        XCTAssertTrue(app.switches["Keep all work on this Mac"].exists)
        XCTAssertTrue(app.buttons["Open"].exists)
        let picture = XCTAttachment(screenshot: app.windows.firstMatch.screenshot())
        picture.name = "menu_bar_panel"
        picture.lifetime = .keepAlways
        add(picture)

        // Contrast is left to the Design tests' contrast check, which reads
        // the colours the panel draws.
        try app.performAccessibilityAudit(for: .all.subtracting(.contrast))
    }
}
