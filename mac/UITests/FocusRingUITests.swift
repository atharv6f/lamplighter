// With Keyboard navigation on, as the Mac app's checks set it, Tab reaches
// the side menu's rows and a chat's head, and each control the keyboard is
// on shows the Mac's focus ring round it.

import AppKit
import XCTest

/// The screens' fixtures in the checkout, beside this test's folder.
private let screens = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent()  // UITests
    .deletingLastPathComponent()
    .appendingPathComponent("Fixtures/screens")

final class FocusRingUITests: XCTestCase {
    /// How long the test waits for the app to draw what it waits for.
    private let drawn: TimeInterval = 30
    /// More Tab presses than the page has stops, so a control Tab never
    /// reaches fails the test rather than looping.
    private let mostTabs = 60

    @MainActor func testTabShowsARingRoundTheSideMenusRowsAndTheChatsHead() throws {
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launchArguments = [
            "--fixture", screens.appendingPathComponent("ChatAsk.json").path,
            // macOS keeps no window state from an earlier run of the test.
            "-ApplePersistenceIgnoreState", "YES",
        ]
        app.launch()
        XCTAssertTrue(app.buttons["Allow once"].waitForExistence(timeout: drawn))

        // A side menu row, and the link to the chat's folder in its head,
        // the rightmost of the controls with the folder's name: the side
        // menu has a row for the folder too.
        for label in ["Jobs", "Larkspur"] {
            let named = app.buttons.matching(NSPredicate(format: "label == %@", label))
            let control = try XCTUnwrap(
                named.allElementsBoundByIndex.max { $0.frame.minX < $1.frame.minX },
                "No control '\(label)'")
            tab(to: control, in: app)
            let ring = try ringPoints(round: control, in: app)
            XCTAssertGreaterThan(ring, 20, "No focus ring round '\(label)'")
        }
    }

    /// Presses Tab until the keyboard is on the control.
    @MainActor private func tab(to control: XCUIElement, in app: XCUIApplication) {
        let focused = NSPredicate(format: "hasKeyboardFocus == true")
        for _ in 0..<mostTabs {
            if focused.evaluate(with: control) { return }
            app.typeKey(.tab, modifierFlags: [])
        }
        XCTFail("Tab never reached '\(control.label)'")
    }

    /// How many points of the focus ring's colour lie in a band just
    /// outside the control, on a picture of the window.
    @MainActor private func ringPoints(round control: XCUIElement, in app: XCUIApplication)
        throws -> Int
    {
        let window = app.windows.firstMatch
        let shot = window.screenshot()
        let picture = XCTAttachment(screenshot: shot)
        picture.name = "focus_ring_\(control.label)"
        picture.lifetime = .keepAlways
        add(picture)
        let image = try XCTUnwrap(
            shot.image.cgImage(forProposedRect: nil, context: nil, hints: nil))
        let scale = CGFloat(image.width) / window.frame.width
        let frame = control.frame.offsetBy(dx: -window.frame.minX, dy: -window.frame.minY)
        let band = frame.insetBy(dx: -5, dy: -5)
        let inside = frame.insetBy(dx: 2, dy: 2)
        let colours = try XCTUnwrap(NSBitmapImageRep(cgImage: image))
        var count = 0
        for y in stride(from: band.minY, to: band.maxY, by: 1 / scale) {
            for x in stride(from: band.minX, to: band.maxX, by: 1 / scale)
            where !inside.contains(CGPoint(x: x, y: y)) {
                guard
                    let colour = colours.colorAt(x: Int(x * scale), y: Int(y * scale))?
                        .usingColorSpace(.sRGB)
                else { continue }
                if isRingBlue(colour) { count += 1 }
            }
        }
        return count
    }

    /// Whether a colour is the focus ring's blue over the app's grounds,
    /// which hold no blue of their own.
    private func isRingBlue(_ colour: NSColor) -> Bool {
        colour.blueComponent - colour.redComponent > 0.25
            && colour.blueComponent - colour.greenComponent > 0.08
    }
}
