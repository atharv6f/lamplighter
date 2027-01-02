// Apple's accessibility audit on the page of jobs, on a job's page and on a
// job's form, each started in the trial app on its screen's fixture; a pick on
// the form, which opens its list and takes a choice; what New job opens; a job
// opened from its card, whose menu holds what can be done with it; an earlier
// result picked on that page; the menu while a run works, which offers no second
// run; the model it runs on, picked there; a part of the page moved by its menu and by a drag, and renamed; and how the
// job works. Each audit judges the page only; the side menu beside it is the shell's, and its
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
        let row = app.buttons.matching(NSPredicate(format: "label CONTAINS 'Bills reminder'"))
            .firstMatch
        XCTAssertTrue(row.waitForExistence(timeout: drawn))
        try auditThePage(holding: row, in: app)
    }

    @MainActor func testAJobsPagePassesTheAudit() throws {
        let app = launched(on: "Job")
        let lately = app.showing("Done lately")
        XCTAssertTrue(lately.waitForExistence(timeout: drawn))
        try auditThePage(holding: lately, in: app)
    }

    @MainActor func testNewJobAsksWhatToLookAfter() throws {
        let app = launched(on: "Jobs")
        let newJob = app.buttons["New job"].firstMatch
        XCTAssertTrue(newJob.waitForExistence(timeout: drawn))
        newJob.click()
        // Only the page of jobs has the button, so the home page is there once
        // it is gone. Both pages ask the same.
        XCTAssertTrue(newJob.waitForNonExistence(timeout: drawn))
        XCTAssertTrue(app.showing("What should it look after?").waitForExistence(timeout: drawn))
    }

    @MainActor func testTheFinishedJobsOpenUnderTheirLine() throws {
        let app = launched(on: "Jobs")
        let finished = app.buttons.matching(NSPredicate(format: "label BEGINSWITH 'Finished'"))
            .firstMatch
        XCTAssertTrue(finished.waitForExistence(timeout: drawn))
        let ended = app.buttons.matching(NSPredicate(format: "label CONTAINS 'Concert tickets'"))
            .firstMatch
        XCTAssertFalse(ended.exists)
        app.bringAboveTheMessageBox(finished)
        finished.click()
        XCTAssertTrue(ended.waitForExistence(timeout: drawn))
    }

    @MainActor func testAJobsMenuHoldsWhatCanBeDoneWithIt() throws {
        let app = launched(on: "Job")
        let more = app.buttons["More for this job"]
        XCTAssertTrue(more.waitForExistence(timeout: drawn))
        more.click()
        for entry in ["Run now", "Pause", "Open the first chat", "How it works", "Delete"] {
            XCTAssertTrue(app.buttons[entry].waitForExistence(timeout: drawn), entry)
        }
        // Its name holds the line under it too.
        let end = app.buttons.matching(NSPredicate(format: "label BEGINSWITH 'End'"))
        XCTAssertTrue(end.firstMatch.exists)
    }

    @MainActor func testTheModelAJobRunsOnIsPickedOnItsPage() throws {
        let app = launched(on: "Job")
        let model = app.buttons.matching(
            NSPredicate(format: "label == 'Model' AND value BEGINSWITH 'Claude Opus 5.6'")
        ).firstMatch
        XCTAssertTrue(model.waitForExistence(timeout: drawn))
        app.bringAboveTheMessageBox(model)
        model.click()
        let other = app.buttons["Qwen4 35B"]
        XCTAssertTrue(other.waitForExistence(timeout: drawn))
        XCTAssertTrue(other.isHittable)
        other.click()
        XCTAssertTrue(other.waitForNonExistence(timeout: drawn))
    }

    @MainActor func testAPartMovesFromItsMenuAndCanGoBack() throws {
        let app = launched(on: "Job.arranged")
        let right = app.buttons["Move to the right"]
        XCTAssertTrue(right.waitForExistence(timeout: drawn))
        right.click()
        XCTAssertTrue(right.waitForNonExistence(timeout: drawn))
        XCTAssertTrue(app.showing("Watch for these moved").waitForExistence(timeout: drawn))
        XCTAssertTrue(app.links["Undo"].exists)
    }

    @MainActor func testAPartIsRenamedWhereItStands() throws {
        let app = launched(on: "Job.arranged")
        let rename = app.buttons["Rename"]
        XCTAssertTrue(rename.waitForExistence(timeout: drawn))
        rename.click()
        let field = app.textFields["Name of this part"]
        XCTAssertTrue(field.waitForExistence(timeout: drawn))
        // The field has the keys by itself, with the name as it was.
        app.typeKey("a", modifierFlags: .command)
        app.typeText("Dates to watch\r")
        XCTAssertTrue(app.showing("Dates to watch").waitForExistence(timeout: drawn))
        XCTAssertFalse(field.exists)
    }

    @MainActor func testAPartIsDraggedBesideAnother() throws {
        let app = launched(on: "Job.arranged")
        let handle = app.buttons["Move or change Watch for these"]
        XCTAssertTrue(handle.waitForExistence(timeout: drawn))
        app.typeKey(.escape, modifierFlags: [])
        XCTAssertTrue(app.buttons["Rename"].waitForNonExistence(timeout: drawn))
        handle.press(forDuration: 0.3, thenDragTo: app.showing("Done lately"))
        XCTAssertTrue(app.showing("Watch for these moved").waitForExistence(timeout: drawn))
    }

    @MainActor func testHowAJobWorksPassesTheAudit() throws {
        let app = launched(on: "JobHow")
        let told = app.showing("Count a class I cancel as a rest day.")
        XCTAssertTrue(told.waitForExistence(timeout: drawn))
        XCTAssertEqual(app.buttons.matching(identifier: "Remove").count, 2)
        try auditThePage(holding: told, in: app)
    }

    @MainActor func testAnEarlierResultShowsOncePicked() throws {
        let app = launched(on: "Job")
        let earlier = app.buttons.matching(
            NSPredicate(format: "label CONTAINS 'The changelog page did not answer'")
        ).firstMatch
        XCTAssertTrue(earlier.waitForExistence(timeout: drawn))
        XCTAssertTrue(app.showing("What changed").exists)
        earlier.click()
        XCTAssertTrue(app.showing("What changed").waitForNonExistence(timeout: drawn))
    }

    @MainActor func testANewJobsFormPassesTheAudit() throws {
        let app = launched(on: "JobForm")
        let brief = app.textViews["What to do"]
        XCTAssertTrue(brief.waitForExistence(timeout: drawn))
        XCTAssertTrue(app.buttons["Set up"].exists)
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

    @MainActor func testARunningJobsPageOffersStopAndNoSecondRun() throws {
        let app = launched(on: "JobLive")
        let stop = app.buttons["Stop"]
        XCTAssertTrue(stop.waitForExistence(timeout: drawn))
        app.buttons["More for this job"].click()
        XCTAssertTrue(app.buttons["Pause"].waitForExistence(timeout: drawn))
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
            // macOS's own help text, under a button where the pointer was left.
            if element.elementType == .helpTag { return true }
            let acrossThePageOnly =
                frame.minX <= element.frame.minX && element.frame.maxX <= frame.maxX
            let elsewhere =
                !acrossThePageOnly
                || !frame.contains(CGPoint(x: element.frame.midX, y: element.frame.midY))
            // The audit's own failure doesn't say which element it is about.
            if !elsewhere {
                XCTFail("\(issue.compactDescription): \(element.debugDescription.prefix(600))")
            }
            return true
        }
    }
}
