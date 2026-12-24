// An app ended by a signal, as by Force Quit, opens its window
// at its next start, also a start in the background as at login. Ended
// after about 20 seconds, a build of the owner's app came back with no
// window, and so never linked to the service, until it was opened again.

import AppKit
import XCTest

/// The screens' fixtures in the checkout, beside this test's folder.
private let screens = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent()  // UITests
    .deletingLastPathComponent()
    .appendingPathComponent("Fixtures/screens")

final class WindowAfterSignalUITests: XCTestCase {
    /// How long the test waits for the app to draw what it waits for.
    private let drawn: TimeInterval = 30
    /// How long the app runs before it is ended. The Mac writes what an
    /// app's windows were some seconds after they change; ended after one
    /// second the app started well, after about 20 it did not.
    private let running: TimeInterval = 25

    @MainActor func testAWindowOpensAfterTheAppWasForceQuit() throws {
        let fixture = screens.appendingPathComponent("Main.json").path
        let app = XCUIApplication()
        // Unlike the other UI tests, this one lets the Mac keep what it
        // keeps of the window between runs: that is what is tested.
        app.launchArguments = ["--fixture", fixture]
        app.launch()
        XCTAssertTrue(app.windows.firstMatch.waitForExistence(timeout: drawn))
        Thread.sleep(forTimeInterval: running)

        let trial = try XCTUnwrap(
            NSRunningApplication.runningApplications(
                withBundleIdentifier: "io.github.atharv6f.lamplighter.trial"
            ).first)
        let place = try XCTUnwrap(trial.bundleURL)
        XCTAssertTrue(trial.forceTerminate())
        XCTAssertTrue(app.wait(for: .notRunning, timeout: drawn))

        // A start in the background, as `open -g` and a login item start it.
        let start = NSWorkspace.OpenConfiguration()
        start.activates = false
        start.arguments = ["--fixture", fixture]
        let started = expectation(description: "the app starts again")
        NSWorkspace.shared.openApplication(at: place, configuration: start) { _, _ in
            started.fulfill()
        }
        wait(for: [started], timeout: drawn)

        let again = XCUIApplication(bundleIdentifier: "io.github.atharv6f.lamplighter.trial")
        XCTAssertTrue(
            again.windows.firstMatch.waitForExistence(timeout: drawn),
            "Started again after Force Quit, the app opened no window")
        again.terminate()
    }
}
