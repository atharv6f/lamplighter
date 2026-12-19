// The chat's scrolling measurement: a chat of 5,000 made-up items, made from
// the chat's fixture into a folder of its own, is opened in the trial app,
// scrolled from the newest item to the oldest, and the app's own record of
// the time between its window's frames is read. Nine frames in ten must
// take at most 16.7 ms, and none over 100 ms.
//
// It measures the Mac it runs on, so it runs only when asked: on the
// owner's Mac, with `TEST_RUNNER_LAMPLIGHTER_MEASURE_SCROLL=1` set for
// `make mac-ui-test`. GitHub's shared Macs would measure their own load.
// A shorter chat, past one page, runs everywhere: it checks that the page
// reads older pages as the owner scrolls up.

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
        // The frames drawn while the app started are not the scroll's.
        Thread.sleep(forTimeInterval: recordWritten)
        let before = frameTimes(in: frames).count

        // The period ends the number, so message 10 is not message 1.
        let oldest = app.showing("Made-up message number 1.")
        let page = try XCTUnwrap(
            app.scrollViews.allElementsBoundByIndex.first {
                $0.frame.contains(CGPoint(x: newest.frame.midX, y: newest.frame.midY))
            })
        for _ in 0..<scrollsAtMost where !(oldest.exists && oldest.isHittable) {
            page.scroll(byDeltaX: 0, deltaY: 600)
        }
        XCTAssertTrue(oldest.exists, "The oldest item was not reached")
        app.typeKey("q", modifierFlags: .command)
        XCTAssertTrue(app.wait(for: .notRunning, timeout: drawn))

        let scrolled = Array(frameTimes(in: frames).dropFirst(before)).sorted()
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

    /// The times between frames the trial app wrote, in milliseconds.
    private func frameTimes(in file: URL) -> [Double] {
        guard let data = FileManager.default.contents(atPath: file.path) else { return [] }
        return String(decoding: data, as: UTF8.self).split(separator: "\n").compactMap {
            Double($0)
        }
    }

    /// The chat's fixture with its timeline swapped for `items` made-up
    /// items, written into the folder.
    private func longChat(of items: Int, in folder: URL) throws -> URL {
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
