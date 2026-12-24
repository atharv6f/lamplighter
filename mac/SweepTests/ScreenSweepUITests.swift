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
// at the layout: no text or control cut off by the window's edge, no two
// texts drawn over each other, and the side menu's Chats heading and
// Settings always there on a page that has the side menu. Each is judged by
// the part of it in sight: a row scrolled out of a scroll view keeps a
// frame past the scroll view's edge, but none of it shows. A menu or drawer
// drawn over the page covers the words under it, which is not an overlap.
// A size with a finding keeps a picture of the window, so the finding can be
// seen.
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

/// The kinds the layout pass looks at: texts and the controls a press reaches.
private let laidOut: Set<XCUIElement.ElementType> = [.staticText, .button, .link]

/// Words on a control that leaves a page: one of them, or the side menu,
/// must be on every page a press opens. "Not now" leaves a set-up page,
/// "Start a chat" its last one, "Get started" the welcome page before them,
/// "Open" the menu bar's panel, and "Got it" a card that tells the owner
/// something, such as the one after a ChatGPT plan is added.
private let waysOut: Set<String> = [
    "Back", "Cancel", "Close", "Done", "Get started", "Got it", "New chat", "Not now", "Open",
    "Settings", "Start a chat",
]

/// The window macOS opens to choose a file. Its buttons are drawn by
/// another program, so the test cannot see its Cancel; Escape closes it.
private let openPanel = "open-panel"

/// Pages whose side menu has no chats by design: an older service that does
/// not offer the chats list draws none, and so no Chats heading.
private let noChatsList: Set<String> = ["needs_newer"]

/// The name the app gives a card it draws over the page on purpose, such
/// as a menu or a drawer (Design's `liesOverThePage()`). Its words cover
/// the page's words under it, and are not an overlap.
private let overThePage = "over-the-page"

/// How tall the window's title bar is, above the page.
private let titleBarHeight: CGFloat = 28

final class ScreenSweepUITests: XCTestCase {
    /// How long the sweep waits for the app to draw what it waits for.
    private let drawn: TimeInterval = 10
    private var findings: [String] = []
    /// The kinds of audit issue already described in full, each once.
    private var described: Set<String> = []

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
        let before = findings.count
        let window = app.windows.firstMatch
        let tree: XCUIElementSnapshot
        do {
            tree = try window.snapshot()
        } catch {
            findings.append("\(place): the window could not be read: \(error)")
            return
        }
        let bounds = tree.frame
        let seen = inSight(tree, within: .infinite, overThePage: false)
        for item in seen where item.frame.intersects(bounds) && !bounds.contains(item.frame) {
            findings.append("\(place): '\(item.label)' is cut off by the window's edge")
        }
        let texts = seen.filter { $0.isText && bounds.contains($0.frame) }
        for (index, one) in texts.enumerated() {
            for other in texts[(index + 1)...]
            where one.isOverThePage == other.isOverThePage && overlaps(one.frame, other.frame) {
                findings.append(
                    "\(place): '\(one.label)' and '\(other.label)' overlap at"
                        + " \(one.frame.intersection(other.frame).integral)")
            }
        }
        if window.buttons["New chat"].exists {
            for landmark in ["Settings"] where !window.buttons[landmark].isHittable {
                findings.append(
                    "\(place): the side menu's \(landmark) cannot be reached, at"
                        + " \(window.buttons[landmark].frame.integral)")
            }
            let page = place.prefix { $0 != " " }
            if !window.staticTexts["Chats"].exists && !noChatsList.contains(String(page)) {
                findings.append("\(place): the side menu's Chats heading is missing")
            }
        }
        if findings.count > before { keepPicture(of: window, named: place) }
    }

    /// Keeps a picture of the window with the results, so a layout finding
    /// can be seen and not only read.
    @MainActor private func keepPicture(of window: XCUIElement, named place: String) {
        let picture = XCTAttachment(screenshot: window.screenshot())
        picture.name = "layout \(place)"
        picture.lifetime = .keepAlways
        add(picture)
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
    /// so one screen's issue does not hide the next screen's. Issues on what
    /// macOS draws around the page are passed over: the app draws none of it.
    @MainActor private func audit(_ name: String, in app: XCUIApplication) {
        let window = app.windows.firstMatch.frame
        do {
            try app.performAccessibilityAudit(for: .all.subtracting(.contrast)) { issue in
                if self.isMacOwn(issue, in: window) { return true }
                let label = issue.element.map { "\($0.elementType.rawValue) '\($0.label)'" }
                let kind = "\(issue.compactDescription) on \(label ?? "no element")"
                self.findings.append("\(name): audit: \(kind)")
                self.describeOnce(kind, issue, on: name)
                return true
            }
        } catch {
            findings.append("\(name): the audit could not run: \(error)")
        }
    }

    /// Whether an audit issue is on something macOS draws, not the app: the
    /// Touch Bar and what is on it, which lie outside the window; the title
    /// bar's buttons; and the window's own content group, which fills the
    /// whole window. An issue with no element at all names nothing the app
    /// could change.
    @MainActor private func isMacOwn(_ issue: XCUIAccessibilityAuditIssue, in window: CGRect)
        -> Bool
    {
        guard let element = issue.element else { return true }
        let frame = element.frame
        // The Touch Bar's frame meets the window's top edge, so an element
        // counts as in the window only with some area inside it.
        let inWindow = window.intersection(frame)
        let titleBar = CGRect(
            x: window.minX, y: window.minY, width: window.width, height: titleBarHeight)
        return inWindow.isNull || inWindow.isEmpty || titleBar.contains(frame) || frame == window
    }

    /// Keeps the audit's whole account of an issue, and the element's place
    /// in the window, the first time its kind is met on a page: a finding
    /// names an element only by its type and label, which is not enough to
    /// find it.
    @MainActor private func describeOnce(
        _ kind: String, _ issue: XCUIAccessibilityAuditIssue, on name: String
    ) {
        let page = name.prefix { $0 != "." }
        guard described.insert("\(page): \(kind)").inserted else { return }
        let element = issue.element?.debugDescription ?? "No element."
        let account = XCTAttachment(
            string: "\(name): \(kind)\n\(issue.detailedDescription)\n\n\(element)")
        account.name = "audit-issue"
        account.lifetime = .keepAlways
        add(account)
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
            if !hasAWayOut(app) && !hasAWayOutOnceInFront(app) {
                // The window in front, as a press may open a window or panel
                // of its own over the page.
                let front = app.windows.firstMatch
                findings.append(
                    "\(name): pressing '\(label)' opened a page with no way out,"
                        + " in the window '\(front.identifier)' titled '\(front.title)'")
            }
            // Whatever the press opened, the fixture is drawn afresh.
            app.typeKey(.escape, modifierFlags: [])
            app.typeKey("r", modifierFlags: .command)
        }
        return true
    }

    /// Every text, button and link under `node`, each cut down to the part
    /// the scroll views around it leave in sight: `sight` is what the scroll
    /// views above `node` show. One with no part in sight is left out. Each
    /// says whether it is on a card over the page, as `node` is when it or
    /// a view above it is one.
    @MainActor private func inSight(
        _ node: XCUIElementSnapshot, within sight: CGRect, overThePage above: Bool
    ) -> [InSight] {
        let isOver = above || node.identifier == overThePage
        var found: [InSight] = []
        if laidOut.contains(node.elementType) {
            let part = node.frame.intersection(sight)
            if !part.isNull && !part.isEmpty {
                found.append(
                    InSight(
                        label: node.label, isText: node.elementType == .staticText, frame: part,
                        isOverThePage: isOver))
            }
        }
        let inner = node.elementType == .scrollView ? sight.intersection(node.frame) : sight
        for child in node.children {
            found += inSight(child, within: inner, overThePage: isOver)
        }
        return found
    }

    /// Whether two texts cover each other by more than two points across
    /// and more than a quarter of the shorter one's height: a line's box
    /// reaches past its letters, so a title's box can touch the line under
    /// it by a few points with no letter drawn over another.
    private func overlaps(_ one: CGRect, _ other: CGRect) -> Bool {
        let common = one.intersection(other)
        let shorter = min(one.height, other.height)
        return !common.isNull && common.width > 2 && common.height > max(2, shorter / 4)
    }

    /// Whether the window shows a way out once the app is brought to the
    /// front again: a link that opens a web page puts the browser in front,
    /// and the app's window cannot be read behind it.
    @MainActor private func hasAWayOutOnceInFront(_ app: XCUIApplication) -> Bool {
        app.activate()
        return hasAWayOut(app)
    }

    /// Whether the window in front shows a control that leaves the page: the
    /// side menu's, or a Back, Cancel, Close or Done. The window to choose a
    /// file always has its Cancel.
    @MainActor private func hasAWayOut(_ app: XCUIApplication) -> Bool {
        let window = app.windows.firstMatch
        if window.identifier == openPanel { return true }
        return (window.buttons.allElementsBoundByIndex + window.links.allElementsBoundByIndex)
            .contains { waysOut.contains($0.label) }
    }
}

/// A text or control as the window shows it: its frame is the part of it
/// in sight.
private struct InSight {
    let label: String
    let isText: Bool
    let frame: CGRect
    /// Whether it is on a card the app draws over the page.
    let isOverThePage: Bool
}
