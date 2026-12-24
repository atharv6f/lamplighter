// With Keyboard navigation on, as the Mac app's checks set it, each stop Tab
// reaches on a chat's page shows where the keyboard is, and Tab reaches the
// side menu's rows.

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
    /// More Tab presses than the page has stops, so a page whose Tab never
    /// comes round again still ends.
    private let mostTabs = 40

    /// One place Tab stopped: what the keyboard was on, and how many points
    /// of the focus ring's colour lay round it.
    private struct Stop {
        let what: String
        let frame: CGRect
        let ring: Int
    }

    @MainActor func testEachTabStopOnAChatShowsWhereTheKeyboardIs() throws {
        let app = XCUIApplication()
        app.launchArguments = [
            "--fixture", screens.appendingPathComponent("ChatAsk.json").path,
            // macOS keeps no window state from an earlier run of the test.
            "-ApplePersistenceIgnoreState", "YES",
        ]
        app.launch()
        XCTAssertTrue(app.buttons["Allow once"].waitForExistence(timeout: drawn))

        let stops = try tabRound(app)
        let list = XCTAttachment(
            string: stops.map { "\($0.what) at \($0.frame): \($0.ring) ring points" }
                .joined(separator: "\n"))
        list.name = "focus_stops"
        list.lifetime = .keepAlways
        add(list)

        XCTAssertTrue(
            stops.contains { $0.what.hasSuffix("'Jobs'") }, "Tab never reached the side menu")
        for stop in stops where stop.ring <= 20 {
            XCTFail("No focus ring round \(stop.what) at \(stop.frame)")
        }
    }

    /// Presses Tab until the keyboard comes back to where it first stopped,
    /// noting each stop.
    @MainActor private func tabRound(_ app: XCUIApplication) throws -> [Stop] {
        var stops: [Stop] = []
        for press in 0..<mostTabs {
            app.typeKey(.tab, modifierFlags: [])
            guard let focused = keyboardsElement(in: app) else {
                stops.append(Stop(what: "nothing", frame: .zero, ring: 0))
                continue
            }
            if let first = stops.first, first.frame == focused.frame { break }
            let what = "\(focused.elementType.rawValue) '\(focused.label)'"
            let ring = try ringPoints(round: focused, in: app, named: "focus_stop_\(press)")
            stops.append(Stop(what: what, frame: focused.frame, ring: ring))
        }
        return stops
    }

    /// The smallest element that says the keyboard is on it.
    @MainActor private func keyboardsElement(in app: XCUIApplication) -> XCUIElement? {
        app.descendants(matching: .any)
            .matching(NSPredicate(format: "hasKeyboardFocus == true"))
            .allElementsBoundByIndex
            .min { $0.frame.width * $0.frame.height < $1.frame.width * $1.frame.height }
    }

    /// How many points of the focus ring's colour lie in a band round the
    /// element's edge, on a picture of the window it keeps.
    @MainActor private func ringPoints(
        round element: XCUIElement, in app: XCUIApplication, named name: String
    ) throws -> Int {
        let window = app.windows.firstMatch
        let shot = window.screenshot()
        let picture = XCTAttachment(screenshot: shot)
        picture.name = name
        picture.lifetime = .keepAlways
        add(picture)
        let image = try XCTUnwrap(
            shot.image.cgImage(forProposedRect: nil, context: nil, hints: nil))
        let scale = CGFloat(image.width) / window.frame.width
        let frame = element.frame.offsetBy(dx: -window.frame.minX, dy: -window.frame.minY)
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
