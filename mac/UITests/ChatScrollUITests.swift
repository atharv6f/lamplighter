// The chat's scrolling measurement: a chat of 5,000 made-up items, made from
// the chat's fixture into a folder of its own, is opened in the trial app,
// scrolled with the wheel from the newest item to the oldest, and the app's
// own record of the time between its window's frames is read while the
// wheel turns. Nine frames in ten must take at most 16.7 ms, and none over
// 100 ms. It stops after six minutes, reached or not.
//
// It measures the Mac it runs on, so it runs only when asked: on the
// owner's Mac, with `TEST_RUNNER_LAMPLIGHTER_MEASURE_SCROLL=1` set for
// `make mac-ui-test`. GitHub's shared Macs would measure their own load.
// A shorter chat, past one page, runs everywhere: it checks that the page
// reads older pages as the owner scrolls up. So does a chat of five pages
// turned with the measurement's own wheel, which notes each batch.

import CoreGraphics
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
    /// One turn of the wheel, in points.
    private let pixelsPerStep: Int32 = 120
    /// The wheel's turns between two looks at whether the oldest item shows.
    /// A look walks every row drawn, which takes longer as the chat grows,
    /// so looks are few.
    private let stepsBetweenLooks = 600
    /// The time between two turns of the wheel: sixty a second.
    private let stepGap: TimeInterval = 1.0 / 60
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

        let app = XCUIApplication()
        app.launchArguments = [
            "--fixture", fixture.path, "--frame-times", frames.path,
            "-ApplePersistenceIgnoreState", "YES",
        ]
        app.launch()
        let newest = app.showing("Made-up reply number \(items / 2).")
        XCTAssertTrue(newest.waitForExistence(timeout: drawn))
        let wheel = wheelToOldest(
            in: app, newest: newest, messages: items / 2, frames: frames,
            for: scrollingAtMost)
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
            let line = ["Reading earlier messages", "This could not be read"].map {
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

    /// A chat of five pages, scrolled with the wheel as the measurement
    /// scrolls it, reads each older page as the line above its first row
    /// comes into view, up to the first message. It runs everywhere, so the
    /// way the measurement turns the wheel is checked on GitHub's Macs too.
    @MainActor func testTheWheelReadsEachOlderPageUpToTheFirstMessage() throws {
        let folder = FileManager.default.temporaryDirectory
            .appendingPathComponent("chat-wheel-\(UUID().uuidString)", isDirectory: true)
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        let fivePages = 5 * pageItems
        let fixture = try longChat(of: fivePages, in: folder)

        let app = XCUIApplication()
        app.launchArguments = ["--fixture", fixture.path, "-ApplePersistenceIgnoreState", "YES"]
        app.launch()
        let newest = app.showing("Made-up reply number \(fivePages / 2).")
        XCTAssertTrue(newest.waitForExistence(timeout: drawn))
        let wheel = wheelToOldest(
            in: app, newest: newest, messages: fivePages / 2, frames: nil, for: 3 * 60)
        let log = XCTAttachment(string: wheel.log.joined(separator: "\n"))
        log.name = "chat_wheel_pages"
        log.lifetime = .keepAlways
        add(log)
        XCTAssertTrue(
            wheel.reached,
            "\(wheel.pages) of 5 pages read, in \(wheel.batches) batches: "
                + wheel.log.joined(separator: "; "))
    }

    /// What turning the wheel toward the oldest item came to: whether the
    /// first message showed, how many pages were drawn, the batches turned,
    /// a line for each batch, and the app's frame times while it turned.
    private struct WheelTurned {
        var reached = false
        var pages = 0
        var batches = 0
        var log: [String] = []
        var frames: [Double] = []
    }

    /// Turns the wheel over the chat, a batch at a time, until its first
    /// message shows or the time is up. After each batch it notes which way
    /// the wheel turned, the pages drawn, and whether the newest reply and
    /// the line above the first row are in view, so a run that stops short
    /// says where it stopped. Only the frames while the wheel turns are
    /// kept: a look at the app's views holds its main thread for the test's
    /// sake.
    @MainActor private func wheelToOldest(
        in app: XCUIApplication, newest: XCUIElement, messages: Int, frames: URL?,
        for seconds: TimeInterval
    ) -> WheelTurned {
        // The period ends the number, so message 10 is not message 1.
        let oldest = app.showing("Made-up message number 1.")
        let line = app.showing("Reading earlier messages")
        // The pointer rests on the chat, where the wheel scrolls it, and
        // each turn is sent to that point.
        newest.hover()
        let point = CGPoint(x: newest.frame.midX, y: newest.frame.midY)
        var turned = WheelTurned()
        // A test runner the Mac does not let post events turns no wheel at
        // all, and says nothing: the log says which it is.
        turned.log.append("events may be posted: \(CGPreflightPostEventAccess())")
        var everMoved = false
        var pixels = pixelsPerStep
        var pages = pagesDrawn(in: app, messages: messages)
        let window = app.windows.firstMatch.frame
        let stop = Date().addingTimeInterval(seconds)
        while !turned.reached, Date() < stop {
            let newestWasAt = newest.frame.minY
            if frames != nil { Thread.sleep(forTimeInterval: recordWritten) }
            let before = frames.map { frameTimes(in: $0).count } ?? 0
            for _ in 0..<stepsBetweenLooks {
                scrollUp(by: pixels, at: point)
                Thread.sleep(forTimeInterval: stepGap)
            }
            if let frames {
                Thread.sleep(forTimeInterval: recordWritten)
                turned.frames += frameTimes(in: frames).dropFirst(before)
            }
            let pagesBefore = pages
            pages = pagesDrawn(in: app, messages: messages)
            let newestAt = newest.frame
            turned.log.append(
                "batch \(turned.batches + 1): wheel \(pixels > 0 ? "up" : "down"),"
                    + " \(pages) pages,"
                    + " newest at y \(Int(newestAt.minY)) in a window to y \(Int(window.maxY)),"
                    + " line \(line.exists ? (line.isHittable ? "in view" : "out of view") : "gone")"
            )
            // A Mac set to natural scrolling turns a wheel the other way.
            // The first batch went up when it brought a page in or moved the
            // newest reply down; whether the newest is hittable does not
            // tell, since a page coming in can leave it so.
            let wentUp = pages > pagesBefore || newestAt.minY > newestWasAt
            if turned.batches == 0, !wentUp { pixels = -pixels }
            everMoved = everMoved || wentUp || newestAt.minY != newestWasAt
            turned.batches += 1
            // Neither way moved the chat, so more turns would not either.
            if turned.batches == 2, !everMoved {
                turned.log.append("the wheel moved nothing either way")
                break
            }
            turned.reached = oldest.exists && oldest.isHittable
        }
        turned.pages = pagesDrawn(in: app, messages: messages)
        return turned
    }

    /// The pages of the long chat drawn so far, newest first: each page of
    /// the service's holds 100 runs, a message and its reply each, so the
    /// first message of the oldest page drawn tells how many came. Found by
    /// halving, since each look walks every row drawn.
    @MainActor private func pagesDrawn(in app: XCUIApplication, messages: Int) -> Int {
        let runsPerPage = pageItems / 2
        let pages = messages / runsPerPage
        // The first message of the page that many pages back from the newest.
        func drawn(_ page: Int) -> Bool {
            app.showing("Made-up message number \(messages - page * runsPerPage + 1).").exists
        }
        var least = 0
        var most = pages - 1
        while least < most {
            let middle = (least + most + 1) / 2
            if drawn(middle) { least = middle } else { most = middle - 1 }
        }
        return drawn(least) ? least + 1 : 0
    }

    /// Turns the wheel at a point on the screen, toward the top for a
    /// positive number. An event straight to the window server, as a mouse
    /// sends: an XCTest scroll looks the app's views over first, which holds
    /// its main thread and would be measured as the app's own slowness.
    private func scrollUp(by pixels: Int32, at point: CGPoint) {
        let turn = CGEvent(
            scrollWheelEvent2Source: nil, units: .pixel, wheelCount: 1, wheel1: pixels,
            wheel2: 0, wheel3: 0)
        turn?.location = point
        turn?.post(tap: .cghidEventTap)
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
