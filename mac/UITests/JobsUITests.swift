// Apple's accessibility audit on a list and on a form: the jobs page's two
// views and a new job's form, each started in the trial app on its screen's
// fixture; a pick on the form, which opens its list and takes a choice; a name
// typed on it, which is still there after a look at the jobs; and a job's page
// while a run works, which offers Stop and Edit and not a second run. Each
// audit judges the page only; the side menu beside it is the shell's, and its
// audit is the shell's. Contrast is left to the Design tests' contrast check,
// which reads the colours the blocks draw.

import XCTest

/// The screens' fixtures in the checkout, beside this test's folder.
private let screens = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent()  // UITests
    .deletingLastPathComponent()
    .appendingPathComponent("Fixtures/screens")

final class JobsUITests: XCTestCase {
    /// How long the test waits for the app to draw what it waits for.
    private let drawn: TimeInterval = 30
    /// How far down the screen a pick may sit and still show its whole list
    /// under it on the runners' 768-point screen.
    private let roomForTheList: CGFloat = 440

    @MainActor func testTheJobsListPassesTheAudit() throws {
        let app = launched(on: "Jobs")
        // A row of the timeline is read from its time, so its name comes second.
        let row = app.buttons.matching(NSPredicate(format: "label CONTAINS 'Bills reminder'"))
            .firstMatch
        XCTAssertTrue(row.waitForExistence(timeout: drawn))
        try auditThePage(holding: row, in: app)
    }

    @MainActor func testTheJobsWeekPassesTheAudit() throws {
        let app = launched(on: "Jobs.week")
        let row = app.showing("Bills reminder")
        XCTAssertTrue(row.waitForExistence(timeout: drawn))
        try auditThePage(holding: row, in: app)
    }

    @MainActor func testANewJobsFormPassesTheAudit() throws {
        let app = launched(on: "JobForm")
        let brief = app.textViews["What to do"]
        XCTAssertTrue(brief.waitForExistence(timeout: drawn))
        XCTAssertTrue(app.buttons["Draft its check"].exists)
        try auditThePage(holding: brief, in: app)
    }

    @MainActor func testAPickOnTheFormOpensItsListAndTakesTheChoice() throws {
        let app = launched(on: "JobForm")
        // The pick is named for its row, and says what is chosen as its
        // value, whose words end in a space, where the time would go.
        let runs = app.buttons.matching(
            NSPredicate(format: "label == 'Runs' AND value BEGINSWITH 'Every day at'")
        ).firstMatch
        XCTAssertTrue(runs.waitForExistence(timeout: drawn))
        // Its list opens under it, so it is brought up the page first: on a
        // small screen the list would open below the screen's bottom.
        let page = app.scrollViews.allElementsBoundByIndex.first {
            $0.frame.minX <= runs.frame.midX && runs.frame.midX <= $0.frame.maxX
        }
        for _ in 0..<20 where runs.frame.maxY > roomForTheList {
            page?.scroll(byDeltaX: 0, deltaY: -100)
        }
        XCTAssertLessThanOrEqual(runs.frame.maxY, roomForTheList, "The pick was not brought up")
        runs.click()
        let weekdays = app.buttons["Weekdays"]
        XCTAssertTrue(weekdays.waitForExistence(timeout: drawn))
        weekdays.click()
        let chosen = app.buttons.matching(
            NSPredicate(format: "label == 'Runs' AND value BEGINSWITH 'Weekdays at'"))
        XCTAssertTrue(chosen.firstMatch.waitForExistence(timeout: drawn))
        // The list closes once a choice is taken.
        XCTAssertFalse(app.buttons["Weekends"].exists)
    }

    @MainActor func testANewJobsFormKeepsWhatWasTypedUntilItIsCancelled() {
        let app = launched(on: "JobForm")
        let name = app.textFields["Name"]
        XCTAssertTrue(name.waitForExistence(timeout: drawn))
        name.click()
        app.typeText("Garden water")
        // The form's way back and the side menu's row both open the jobs.
        app.buttons["Jobs"].firstMatch.click()
        let newJob = app.buttons["New job"].firstMatch
        XCTAssertTrue(newJob.waitForExistence(timeout: drawn))
        newJob.click()
        XCTAssertTrue(name.waitForExistence(timeout: drawn))
        XCTAssertEqual(name.value as? String, "Garden water")

        app.buttons["Cancel"].firstMatch.click()
        XCTAssertTrue(newJob.waitForExistence(timeout: drawn))
        newJob.click()
        XCTAssertTrue(name.waitForExistence(timeout: drawn))
        XCTAssertEqual(name.value as? String ?? "", "")
    }

    @MainActor func testARunningJobsPageOffersStopAndEditButNotRunNow() throws {
        let app = launched(on: "JobLive")
        let stop = app.buttons["Stop"]
        XCTAssertTrue(stop.waitForExistence(timeout: drawn))
        XCTAssertTrue(app.buttons["Edit"].exists)
        XCTAssertFalse(app.buttons["Run now"].exists)
    }

    @MainActor private func launched(on screen: String) -> XCUIApplication {
        let app = XCUIApplication()
        app.launchArguments = [
            "--fixture", screens.appendingPathComponent(screen + ".json").path,
            // macOS keeps no window state from an earlier run of the test.
            "-ApplePersistenceIgnoreState", "YES",
        ]
        app.launch()
        return app
    }

    /// Audits the page that holds the element: the scroll view across whose
    /// width it sits. An issue elsewhere on the window is another part's, and
    /// so is one on an element wider than the page, such as the window's own
    /// content, which holds the side menu too.
    @MainActor private func auditThePage(holding element: XCUIElement, in app: XCUIApplication)
        throws
    {
        let page = try XCTUnwrap(
            app.scrollViews.allElementsBoundByIndex.first {
                $0.frame.minX <= element.frame.midX && element.frame.midX <= $0.frame.maxX
            })
        let frame = page.frame
        try app.performAccessibilityAudit(for: .all.subtracting(.contrast)) { issue in
            guard let element = issue.element else { return false }
            let acrossThePageOnly =
                frame.minX <= element.frame.minX && element.frame.maxX <= frame.maxX
            return !acrossThePageOnly
                || !frame.contains(CGPoint(x: element.frame.midX, y: element.frame.midY))
        }
    }
}
