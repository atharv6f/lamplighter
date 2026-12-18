// The key's set-up page in the trial app, on its screen's fixture: a click
// on "Copy" beside the command that puts the new key into the anchor puts
// that command on the clipboard, whole, and the control says so.

import AppKit
import XCTest

/// The screens' fixtures in the checkout, beside this test's folder.
private let screens = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent()  // UITests
    .deletingLastPathComponent()
    .appendingPathComponent("Fixtures/screens")

final class KeyCommandUITests: XCTestCase {
    /// How long the test waits for the app to draw what it waits for.
    private let drawn: TimeInterval = 30

    @MainActor func testCopyPutsTheAddCommandOnTheClipboard() {
        let app = XCUIApplication()
        app.launchArguments = [
            "--fixture", screens.appendingPathComponent("KeySetupAdmin.json").path,
            // macOS keeps no window state from an earlier run of the test.
            "-ApplePersistenceIgnoreState", "YES",
        ]
        app.launch()
        let copy = app.buttons["Copy"]
        XCTAssertTrue(copy.waitForExistence(timeout: drawn))
        NSPasteboard.general.clearContents()
        copy.click()
        XCTAssertTrue(app.buttons["Copied"].waitForExistence(timeout: drawn))
        let copied = NSPasteboard.general.string(forType: .string) ?? ""
        XCTAssertTrue(
            copied.hasPrefix(
                "sudo /bin/sh -c 'umask 022 && /bin/mkdir -p /private/etc/lamplighter/keys"))
        XCTAssertTrue(copied.hasSuffix("/private/etc/lamplighter/keys/" + fixtureKeyId + "'"))
        let picture = XCTAttachment(screenshot: app.windows.firstMatch.screenshot())
        picture.name = "key_command_copied"
        picture.lifetime = .keepAlways
        add(picture)
    }
}

/// The key id the KeySetupAdmin fixture gives the key being set up.
private let fixtureKeyId = "4f2a91c73b5e08d23b5e08d23b5e08d23b5e08d23b5e08d23b5e08d23b5e08d2"
