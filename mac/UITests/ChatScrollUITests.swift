// The chat's scrolling measurement: a chat of 5,000 made-up items, made from
// the chat's fixture into a folder of its own, is opened in the trial app,
// scrolled with the trial app's own wheel from the newest item to the
// oldest, and the app's own record of the time between its window's frames
// is read while the wheel turns. Nine frames in ten must take at most
// 16.7 ms, and none over 100 ms. It stops after six minutes, reached or
// not.
//
// It measures the Mac it runs on, so it runs only when asked: on the
// owner's Mac, with `TEST_RUNNER_LAMPLIGHTER_MEASURE_SCROLL=1` set for
// `make mac-ui-test`. GitHub's shared Macs would measure their own load.
// A shorter chat, past one page, runs everywhere: it checks that the page
// reads older pages as the owner scrolls up. So does a chat of five pages
// turned with the measurement's own wheel, which notes each batch.

import XCTest

/// The fixtures' folder in the checkout, beside this test's folder.
private let fixtures = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent()  // UITests
    .deletingLastPathComponent()
    .appendingPathComponent("Fixtures")

final class ChatScrollUITests: XCTestCase {
    /// How long the test waits for the app to draw what it waits for.
    private let drawn: TimeInterval = 60
    /// The items in the chat: a message and its reply for each run.
    private let items = 5_000
    /// The scrolls the test may take to reach the oldest item.
    private let scrollsAtMost = 2_000
    /// The items in a page of the service's timeline.
    private let pageItems = 200
    /// How long the measurement may scroll before it stops: the owner's Mac
    /// is held while it runs.
    private let scrollingAtMost: TimeInterval = 6 * 60
    /// The wheel's time between two looks at whether the oldest item
    /// shows. A look walks every row drawn, which takes longer as the chat
    /// grows, so looks are few.
    private let turningBetweenLooks: TimeInterval = 10
    /// The trial app writes its record of frames once a second.
    private let recordWritten: TimeInterval = 1.5

    @MainActor func testAChatOfFiveThousandItemsScrollsSmoothly() throws {
        try XCTSkipUnless(
            ProcessInfo.processInfo.environment["LAMPLIGHTER_MEASURE_SCROLL"] == "1",
            "The scrolling measurement runs only on the owner's Mac, when asked")
        let folder = FileManager.default.temporaryDirectory
            .appendingPathComponent("chat-scroll-\(UUID().uuidString)", isDirectory: true)
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        let fixture = try longChat(of: items, in: folder)
        let frames = folder.appendingPathComponent("frames.txt")
        let book = try bookFolder(in: folder)

        let app = XCUIApplication()
        // The wheel's flag, which has no value, comes last: macOS reads the
        // arguments as pairs of a name and a value, and a flag just before
        // the persistence pair would take its name as a value, so a window
        // state an earlier test left would be kept.
        app.launchArguments = [
            "--fixture", fixture.path, "--frame-times", frames.path, "--book", book.path,
            "-ApplePersistenceIgnoreState", "YES", "--turn-wheel",
        ]
        app.launch()
        let newest = app.showing("Made-up reply number \(items / 2).")
        XCTAssertTrue(newest.waitForExistence(timeout: drawn))
        let wheel = try wheelToOldest(
            in: app, book: book, frames: frames, for: scrollingAtMost)
        let reach = "\(wheel.pages) of \(items / pageItems) pages read, in \(wheel.batches) batches"
        let reachNote = XCTAttachment(
            string: ([reach] + wheel.log).joined(separator: "\n"))
        reachNote.name = "chat_scroll_reach"
        reachNote.lifetime = .keepAlways
        add(reachNote)
        XCTAssertTrue(
            wheel.reached,
            "The oldest item was not reached in \(Int(scrollingAtMost)) s: \(reach)")
        app.typeKey("q", modifierFlags: .command)
        XCTAssertTrue(app.wait(for: .notRunning, timeout: drawn))

        let scrolled = wheel.frames.sorted()
        XCTAssertFalse(scrolled.isEmpty, "No frame was recorded while the chat scrolled")
        // The time nine frames in ten keep within.
        let ninthTenth = scrolled[(scrolled.count * 9 + 9) / 10 - 1]
        let summary = String(
            format: "%d frames: nine in ten within %.1f ms, the longest %.1f ms",
            scrolled.count, ninthTenth, scrolled.last ?? 0)
        let note = XCTAttachment(string: summary)
        note.name = "chat_scroll"
        note.lifetime = .keepAlways
        add(note)
        XCTAssertLessThanOrEqual(ninthTenth, 16.7, summary)
        XCTAssertLessThanOrEqual(scrolled.last ?? 0, 100, summary)
    }

    /// A chat longer than the service's page of 200 items opens on its
    /// newest page, and scrolls back to its first message: the page reads
    /// each older page as the owner scrolls up to it.
    @MainActor func testAChatLongerThanAPageScrollsBackToItsFirstMessage() throws {
        let folder = FileManager.default.temporaryDirectory
            .appendingPathComponent("chat-pages-\(UUID().uuidString)", isDirectory: true)
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        let longer = 600
        let fixture = try longChat(of: longer, in: folder)

        let app = XCUIApplication()
        app.launchArguments = ["--fixture", fixture.path, "-ApplePersistenceIgnoreState", "YES"]
        app.launch()
        let newest = app.showing("Made-up reply number \(longer / 2).")
        XCTAssertTrue(newest.waitForExistence(timeout: drawn))
        let oldest = app.showing("Made-up message number 1.")
        XCTAssertFalse(oldest.exists, "More than the newest page was drawn at once")

        let page = try XCTUnwrap(
            app.scrollViews.allElementsBoundByIndex.first {
                $0.frame.contains(CGPoint(x: newest.frame.midX, y: newest.frame.midY))
            })
        for _ in 0..<scrollsAtMost where !(oldest.exists && oldest.isHittable) {
            page.scroll(byDeltaX: 0, deltaY: 600)
        }
        XCTAssertTrue(oldest.exists, "The first message was not reached")
    }

    /// While the line that asks for older items stays in view, each page
    /// that comes in asks for the next one, until the chat's first message
    /// is in. Here a page holds one item and the chat four, so the whole
    /// chat fits in the window and the line is in view as each page comes,
    /// with no scroll: the first line too, from the moment the chat opens.
    @MainActor func testPagesShorterThanTheWindowAreReadUntilTheFirstMessage() throws {
        let folder = FileManager.default.temporaryDirectory
            .appendingPathComponent("chat-short-pages-\(UUID().uuidString)", isDirectory: true)
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        let short = 4
        let fixture = try longChat(of: short, in: folder, page: 1)

        let app = XCUIApplication()
        app.launchArguments = ["--fixture", fixture.path, "-ApplePersistenceIgnoreState", "YES"]
        app.launch()
        XCTAssertTrue(
            app.showing("Made-up reply number \(short / 2).").waitForExistence(timeout: drawn))
        let first = app.showing("Made-up message number 1.").waitForExistence(timeout: drawn)
        if !first {
            // What the chat holds when it stops, to tell a page never asked
            // for from one that came and was not drawn.
            let shown = (1...short / 2).flatMap { number in
                ["message", "reply"].map { kind in
                    "\(kind) \(number): \(app.showing("Made-up \(kind) number \(number).").exists)"
                }
            }
            // The line above the first row: reading, or failed.
            let line = ["Loading earlier messages", "This could not be read"].map {
                "\($0): \(app.showing($0).exists)"
            }
            let held = XCTAttachment(string: (shown + line).joined(separator: "\n"))
            held.name = "chat_short_pages_held"
            held.lifetime = .keepAlways
            add(held)
            let picture = XCTAttachment(screenshot: app.screenshot())
            picture.name = "chat_short_pages"
            picture.lifetime = .keepAlways
            add(picture)
        }
        XCTAssertTrue(
            first, "A page that came in with the line above it in view did not ask for the next")
    }

    /// A chat of five pages, scrolled with the app's wheel as the
    /// measurement scrolls it, reads each older page as the line above its first row
    /// comes into view, up to the first message. It runs everywhere, so the
    /// way the measurement turns the wheel is checked on GitHub's Macs too.
    @MainActor func testTheWheelReadsEachOlderPageUpToTheFirstMessage() throws {
        let folder = FileManager.default.temporaryDirectory
            .appendingPathComponent("chat-wheel-\(UUID().uuidString)", isDirectory: true)
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        let fivePages = 5 * pageItems
        let fixture = try longChat(of: fivePages, in: folder)
        let book = try bookFolder(in: folder)

        let app = XCUIApplication()
        // The wheel's flag comes last, as in the measurement.
        app.launchArguments = [
            "--fixture", fixture.path, "--book", book.path, "-ApplePersistenceIgnoreState", "YES",
            "--turn-wheel",
        ]
        let counts = folder.appendingPathComponent("diag_counts.txt")
        app.launchEnvironment["DIAG_KEYS_LOG"] = counts.path
        app.launch()
        let newest = app.showing("Made-up reply number \(fivePages / 2).")
        XCTAssertTrue(newest.waitForExistence(timeout: drawn))
        let wheel = try wheelToOldest(in: app, book: book, frames: nil, for: 3 * 60)
        let log = XCTAttachment(string: wheel.log.joined(separator: "\n"))
        log.name = "chat_wheel_pages"
        log.lifetime = .keepAlways
        add(log)
        XCTAssertTrue(
            wheel.reached,
            "\(wheel.pages) of 5 pages read, in \(wheel.batches) batches: "
                + wheel.log.joined(separator: "; "))
        // A row of the pages read, far from the window, is not made: each
        // row made costs every frame of a scroll, wherever it is.
        let middle = app.showing("Made-up reply number \(fivePages / 4).")
        XCTAssertFalse(middle.exists, "A row far from the window was made")
        Thread.sleep(forTimeInterval: 4)
        let written = (try? String(contentsOf: counts, encoding: .utf8)) ?? "no log"
        let countsNote = XCTAttachment(string: written)
        countsNote.name = "diag_counts"
        countsNote.lifetime = .keepAlways
        add(countsNote)
        addTeardownBlock { @MainActor in
            let after = (try? String(contentsOf: counts, encoding: .utf8)) ?? "no log"
            let note = XCTAttachment(string: after)
            note.name = "diag_counts_after"
            note.lifetime = .keepAlways
            self.add(note)
        }
        // The page is audited with its older rows in, which are a group of
        // their own, as the chat's own audit does: right of the side menu,
        // and contrast left to the Design tests.
        let window = app.windows.firstMatch.frame
        let left = app.textViews["Message"].frame.minX - 60
        let page = CGRect(
            x: left, y: window.minY, width: window.maxX - left, height: window.height)
        try app.performAccessibilityAudit(for: .all.subtracting(.contrast)) { issue in
            guard let element = issue.element else { return false }
            return !page.contains(element.frame)
        }
    }

    /// What turning the wheel toward the oldest item came to: whether the
    /// first message showed, how many pages were read, the batches turned,
    /// a line for each batch, and the app's frame times while it turned.
    private struct WheelTurned {
        var reached = false
        var pages = 0
        var batches = 0
        var log: [String] = []
        var frames: [Double] = []
    }

    /// Lets the app's wheel turn over the chat, a batch of time at a time,
    /// until its first message shows or the time is up. After each batch it
    /// notes the pages read, and where the talk's scroller and the line
    /// above the first row are, so a run that stops short says where it
    /// stopped.
    /// Only the frames while the wheel turns are kept: a look at the app's
    /// views holds its main thread for the test's sake.
    @MainActor private func wheelToOldest(
        in app: XCUIApplication, book: URL, frames: URL?, for seconds: TimeInterval
    ) throws -> WheelTurned {
        // The period ends the number, so message 10 is not message 1.
        let oldest = app.showing("Made-up message number 1.")
        let line = app.showing("Reading earlier messages")
        var turned = WheelTurned()
        var pages = pagesRead(in: book)
        // The talk makes no row far from its window, so the newest reply
        // goes once the wheel takes it out of sight, and the talk's scroller
        // says how far the wheel has gone. The talk is the tallest scroll
        // view: the side menu's chats and the composer stand in lower ones.
        let talk = try XCTUnwrap(
            app.scrollViews.allElementsBoundByIndex.max { $0.frame.height < $1.frame.height })
        var at = scrolled(talk)
        let stop = Date().addingTimeInterval(seconds)
        while !turned.reached, Date() < stop {
            if frames != nil { Thread.sleep(forTimeInterval: recordWritten) }
            let before = frames.map { frameTimes(in: $0).count } ?? 0
            Thread.sleep(forTimeInterval: turningBetweenLooks)
            if let frames {
                Thread.sleep(forTimeInterval: recordWritten)
                turned.frames += frameTimes(in: frames).dropFirst(before)
            }
            let pagesBefore = pages
            let wasAt = at
            pages = pagesRead(in: book)
            at = scrolled(talk)
            turned.batches += 1
            turned.log.append(
                "batch \(turned.batches): \(pages) pages,"
                    + " scroller \(at.map { "at \(Int($0 * 100))%" } ?? "hidden"),"
                    + " line \(line.exists ? (line.isHittable ? "in view" : "out of view") : "gone")"
            )
            turned.reached = oldest.exists && oldest.isHittable
            // A batch that read no page and left the scroller where it was
            // scrolled nothing, and more time would not either.
            if !turned.reached, pages == pagesBefore, at == wasAt {
                turned.log.append("the wheel moved nothing")
                break
            }
        }
        turned.pages = pagesRead(in: book)
        return turned
    }

    /// Where the talk's scroller stands, from 0 at the talk's top to 1 at
    /// its end, or nil while it is hidden, as an overlay scroller is while
    /// the talk stands still.
    @MainActor private func scrolled(_ talk: XCUIElement) -> Double? {
        let scroller = talk.scrollBars.firstMatch
        return scroller.exists ? (scroller.value as? NSNumber)?.doubleValue : nil
    }

    /// A folder for the trial app's request book, which must be there
    /// before the app starts.
    private func bookFolder(in folder: URL) throws -> URL {
        let book = folder.appendingPathComponent("book", isDirectory: true)
        try FileManager.default.createDirectory(at: book, withIntermediateDirectories: true)
        return book
    }

    /// The pages of the long chat read so far, the newest included: the
    /// asks for the chat's timeline in the trial app's request book. Rows
    /// far from the window are not made, so the rows drawn cannot tell.
    private func pagesRead(in book: URL) -> Int {
        let files =
            (try? FileManager.default.contentsOfDirectory(at: book, includingPropertiesForKeys: nil))
            ?? []
        return files.reduce(0) { count, file in
            let lines = (FileManager.default.contents(atPath: file.path)).map {
                String(decoding: $0, as: UTF8.self).split(separator: "\n")
            }
            return count + (lines?.filter { $0.contains("\"session.timeline\"") }.count ?? 0)
        }
    }

    /// The times between frames the trial app wrote, in milliseconds.
    private func frameTimes(in file: URL) -> [Double] {
        guard let data = FileManager.default.contents(atPath: file.path) else { return [] }
        return String(decoding: data, as: UTF8.self).split(separator: "\n").compactMap {
            Double($0)
        }
    }

    /// The chat's fixture with its timeline swapped for `items` made-up
    /// items, written into the folder. `page` is the service's page length,
    /// when it is not the fixture's own.
    private func longChat(of items: Int, in folder: URL, page: Int? = nil) throws -> URL {
        let data = try XCTUnwrap(
            FileManager.default.contents(
                atPath: fixtures.appendingPathComponent("screens/Chat.json").path))
        var fixture = try XCTUnwrap(JSONSerialization.jsonObject(with: data) as? [String: Any])
        var records = try XCTUnwrap(fixture["records"] as? [String: Any])
        let session = "ses_made_up_1"
        var timeline: [[String: Any]] = []
        var runs: [[String: Any]] = []
        for number in 1...(items / 2) {
            let run = "run_made_up_long_\(number)"
            let at = Date(timeIntervalSince1970: 1_765_000_000 + Double(number) * 60)
            timeline.append(
                item(
                    "message", number: number, run: run, at: at,
                    text: "Made-up message number \(number).", source: "you"))
            timeline.append(
                item(
                    "reply", number: number, run: run, at: at.addingTimeInterval(20),
                    text: "Made-up reply number \(number).", source: "model"))
            runs.append(endedRun(run, session: session, at: at))
        }
        records["timelines"] = [session: timeline]
        records["runs"] = runs
        // The chat's newest run is the last one made.
        records["sessions"] = (records["sessions"] as? [[String: Any]])?.map { each in
            guard each["id"] as? String == session else { return each }
            return each.merging(["run": runs.last?["id"] ?? NSNull()]) { $1 }
        }
        fixture["records"] = records
        if let page {
            var hello = try XCTUnwrap(fixture["hello"] as? [String: Any])
            var limits = try XCTUnwrap(hello["limits"] as? [String: Any])
            limits["page"] = page
            hello["limits"] = limits
            fixture["hello"] = hello
        }
        fixture.removeValue(forKey: "acts")
        let file = folder.appendingPathComponent("Chat.long.json")
        try JSONSerialization.data(withJSONObject: fixture).write(to: file)
        return file
    }

    private func item(
        _ kind: String, number: Int, run: String, at: Date, text: String, source: String
    ) -> [String: Any] {
        var item: [String: Any] = [
            "kind": kind, "id": "itm_made_up_\(kind)_\(number)", "run": run, "at": time(at),
            "text": ["text": text, "source": source, "unseen": [], "cut": false],
        ]
        if kind == "message" {
            item.merge(["sent_from": "mac", "kept": false, "taken_back": false]) { $1 }
        } else {
            item.merge(["reply_kind": "reply", "held": false, "maybe_repeat": false]) { $1 }
        }
        return item
    }

    private func endedRun(_ run: String, session: String, at: Date) -> [String: Any] {
        [
            "id": run, "session": session, "trigger": "message", "attempt": 1, "state": "ended",
            "started_at": time(at), "ended_at": time(at.addingTimeInterval(20)),
            "reason": "done", "differs": false, "private": false, "mode": "auto",
            "config": "cfg_made_up", "code_revision": "made-up-revision", "changes": 0,
            "can_undo": false, "second_look": [], "seen": true,
        ]
    }

    private func time(_ date: Date) -> String {
        date.formatted(.iso8601)
    }
}
