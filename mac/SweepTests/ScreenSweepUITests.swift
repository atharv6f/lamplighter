// The nightly sweep over every screen: the trial app is started once on the
// fixtures' folder and steps through each fixture. On each it runs Apple's
// accessibility audit, types into every text field and reads the words back,
// and presses every link and button, drawing the fixture afresh after each
// press. It writes down every audit issue, every field that did not take the
// typing, every press that quit the app, and every press that left a page
// with no way out. The findings are kept with the results as one text, and
// the test fails when there is any.
//
// A second pass sets the window to three sizes on each fixture and looks
// at the layout: no text or control cut off by the window's edge outside a
// scroll view, no two texts drawn over each other, and the side menu's
// Chats heading and Settings always there on a page that has the side menu.
//
// With a request book asked for, the trial app writes every line it sends
// into it, for the nightly job to replay on the whole service.
//
// It runs from its own scheme each night, not on a pull request: a press on
// every control of every screen takes too long for one.

import XCTest

/// The fixtures' folder in the checkout, beside this test's folder.
private let fixtures = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent()  // SweepTests
    .deletingLastPathComponent()
    .appendingPathComponent("Fixtures")

/// The words typed into each field: plain, and found again by its start.
private let typed = "sweep words"

/// Words on a control that leaves a page: one of them, or the side menu,
/// must be on every page a press opens.
private let waysOut: Set<String> = ["Back", "Cancel", "Close", "Done", "New chat", "Settings"]

final class ScreenSweepUITests: XCTestCase {
    /// How long the sweep waits for the app to draw what it waits for.
    private let drawn: TimeInterval = 10
    private var findings: [String] = []

    @MainActor func testEveryScreenPassesTheSweep() throws {
        var app = launched()
        let count = try fixtureCount()
        for place in 0..<count {
            let name = shownFixture(in: app)
            audit(name, in: app)
            typeInEveryField(name, in: app)
            if !pressEveryControl(name, in: app) {
                // The app quit on a press: start it again and step back to
                // the next fixture.
                app = launched()
                for _ in 0...place { app.typeKey("]", modifierFlags: .command) }
                continue
            }
            app.typeKey("]", modifierFlags: .command)
        }
        let report = XCTAttachment(string: findings.joined(separator: "\n"))
        report.name = "sweep-findings"
        report.lifetime = .keepAlways
        add(report)
        XCTAssertTrue(findings.isEmpty, "\(findings.count) findings; see sweep-findings")
    }

    @MainActor func testEveryScreenFitsEverySize() throws {
        let app = launched()
        let sizes = [
            "1000 × 640: the least size", "1280 × 800: a common laptop window",
            "1440 × 900: the design's size",
        ]
        for _ in 0..<(try fixtureCount()) {
            let name = shownFixture(in: app)
            for size in sizes {
                app.menuBars.menuBarItems["Window Size"].click()
                app.menuBars.menuItems[size].click()
                checkLayout("\(name) at \(size.prefix { $0 != ":" })", in: app)
            }
            app.typeKey("]", modifierFlags: .command)
        }
        let report = XCTAttachment(string: findings.joined(separator: "\n"))
        report.name = "layout-findings"
        report.lifetime = .keepAlways
        add(report)
        XCTAssertTrue(findings.isEmpty, "\(findings.count) findings; see layout-findings")
    }

    /// Writes down what is cut off, what overlaps, and a missing side menu
    /// landmark, on the window as it is now.
    @MainActor private func checkLayout(_ place: String, in app: XCUIApplication) {
        let window = app.windows.firstMatch
        let bounds = window.frame
        let scrolls = window.scrollViews.allElementsBoundByIndex.map(\.frame)
        let texts = window.staticTexts.allElementsBoundByIndex.filter { !$0.frame.isEmpty }
        let controls = window.buttons.allElementsBoundByIndex + window.links.allElementsBoundByIndex
        for element in texts + controls where cutOff(element.frame, in: bounds, scrolls: scrolls) {
            findings.append("\(place): '\(element.label)' is cut off by the window's edge")
        }
        let shown = texts.map(\.frame).filter { bounds.contains($0) }
        for (index, one) in shown.enumerated() {
            for other in shown[(index + 1)...] where overlaps(one, other) {
                findings.append("\(place): two texts overlap at \(one.integral)")
            }
        }
        if window.buttons["New chat"].exists {
            for landmark in ["Settings"] where !window.buttons[landmark].isHittable {
                findings.append("\(place): the side menu's \(landmark) cannot be reached")
            }
            if !window.staticTexts["Chats"].exists {
                findings.append("\(place): the side menu's Chats heading is missing")
            }
        }
    }

    @MainActor private func launched() -> XCUIApplication {
        let app = XCUIApplication()
        app.launchArguments = [
            "--fixtures", fixtures.path,
            // macOS keeps no window state from an earlier run of the test.
            "-ApplePersistenceIgnoreState", "YES",
        ]
        // The request book: every line the presses and typing make the app
        // send, which the nightly job replays on the whole service. It is
        // asked for with `TEST_RUNNER_LAMPLIGHTER_BOOK` set to a folder.
        if let book = ProcessInfo.processInfo.environment["LAMPLIGHTER_BOOK"] {
            app.launchArguments += ["--book", book]
        }
        app.launch()
        XCTAssertTrue(app.windows.firstMatch.waitForExistence(timeout: drawn))
        return app
    }

    /// How many fixtures the trial app steps through: every `.json` under
    /// the folder, as its stepper finds them.
    private func fixtureCount() throws -> Int {
        let walker = FileManager.default.enumerator(at: fixtures, includingPropertiesForKeys: nil)
        return (walker?.allObjects ?? []).compactMap { $0 as? URL }
            .filter { $0.pathExtension == "json" }.count
    }

    /// The fixture shown, from the window's title.
    @MainActor private func shownFixture(in app: XCUIApplication) -> String {
        app.windows.firstMatch.title.replacingOccurrences(of: "Lamplighter Trial: ", with: "")
    }

    /// Apple's audit, minus contrast, which the Design tests measure from
    /// the colours. Every issue is written down instead of failing at once,
    /// so one screen's issue does not hide the next screen's.
    @MainActor private func audit(_ name: String, in app: XCUIApplication) {
        do {
            try app.performAccessibilityAudit(for: .all.subtracting(.contrast)) { issue in
                let label = issue.element.map { "\($0.elementType.rawValue) '\($0.label)'" }
                self.findings.append(
                    "\(name): audit: \(issue.compactDescription) on \(label ?? "no element")")
                return true
            }
        } catch {
            findings.append("\(name): the audit could not run: \(error)")
        }
    }

    /// Clicks every text field and text view, types, and reads the words
    /// back. A field that is not hittable is left: the page may scroll it
    /// away, and the layout checks look at that.
    @MainActor private func typeInEveryField(_ name: String, in app: XCUIApplication) {
        let window = app.windows.firstMatch
        let fields =
            window.textFields.allElementsBoundByIndex + window.textViews.allElementsBoundByIndex
        for (index, field) in fields.enumerated() where field.isHittable && field.isEnabled {
            let label = field.label.isEmpty ? "field \(index + 1)" : "'\(field.label)'"
            field.click()
            field.typeText(typed)
            let value = String(describing: field.value ?? "")
            if !value.contains(typed) {
                findings.append("\(name): the field \(label) did not take typing")
            }
            app.typeKey("r", modifierFlags: .command)
        }
    }

    /// Presses each link and button of the fixture once, drawing it afresh
    /// after each. Says false when a press quit the app.
    @MainActor private func pressEveryControl(_ name: String, in app: XCUIApplication) -> Bool {
        let window = app.windows.firstMatch
        let labels = (window.links.allElementsBoundByIndex + window.buttons.allElementsBoundByIndex)
            .filter { $0.isHittable && $0.isEnabled && !$0.label.isEmpty }.map(\.label)
        for label in Set(labels).sorted() {
            let control = window.descendants(matching: .any)
                .matching(NSPredicate(format: "label == %@", label)).firstMatch
            guard control.exists, control.isHittable else { continue }
            control.click()
            guard app.wait(for: .runningForeground, timeout: 2) else {
                findings.append("\(name): pressing '\(label)' quit the app")
                return false
            }
            if !hasAWayOut(app) {
                findings.append("\(name): pressing '\(label)' opened a page with no way out")
            }
            // Whatever the press opened, the fixture is drawn afresh.
            app.typeKey(.escape, modifierFlags: [])
            app.typeKey("r", modifierFlags: .command)
        }
        return true
    }

    /// Whether a frame runs past the window's edge, other than inside a
    /// scroll view whose content runs on past its own edge on purpose.
    private func cutOff(_ frame: CGRect, in window: CGRect, scrolls: [CGRect]) -> Bool {
        guard frame.intersects(window), !window.contains(frame) else { return false }
        return !scrolls.contains { $0.intersects(frame) && !$0.contains(frame) }
    }

    /// Whether two texts cover each other by more than two points each way:
    /// a touch at a line's edge is not an overlap.
    private func overlaps(_ one: CGRect, _ other: CGRect) -> Bool {
        let common = one.intersection(other)
        return !common.isNull && common.width > 2 && common.height > 2
    }

    /// Whether the window shows a control that leaves the page: the side
    /// menu's, or a Back, Cancel, Close or Done.
    @MainActor private func hasAWayOut(_ app: XCUIApplication) -> Bool {
        let window = app.windows.firstMatch
        return (window.buttons.allElementsBoundByIndex + window.links.allElementsBoundByIndex)
            .contains { waysOut.contains($0.label) }
    }
}
