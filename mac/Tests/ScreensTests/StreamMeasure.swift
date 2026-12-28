// Measures what one more piece of a streaming reply costs. Not kept.

import AppKit
import LinkRecords
import SwiftUI
import TestKit
import Testing

@testable import Core
@testable import Screens

private let paragraph = """
    ## Part of a made-up answer
    Some **bold** words and `code`, then a longer run of plain words that wraps over a few lines so that it looks like what a model writes when it explains a thing at length.

    - one item with some words
    - another item with a few more words

    ```swift
    let tea = 1
    let cake = tea + 2
    ```

    More plain words after the code, and a [link](https://example.com/made-up).


    """

private func text(_ count: Int) -> String {
    String(String(repeating: paragraph, count: count / paragraph.count + 1).prefix(count))
}

private func marked(_ text: String) -> MarkedText {
    MarkedText(text: text, source: .model, unseen: [], cut: false)
}

@MainActor private struct OldLive: View {
    let live: LiveText
    var body: some View {
        MarkedTextView(
            reply: live.text, blocks: formattedReply(live.text), roles: .chatReply,
            outsideLabel: "outside")
    }
}
@MainActor private struct NewLive: View {
    let live: LiveText
    var body: some View {
        let _ = live.text
        GrowingReply(forms: live.forms)
    }
}

@MainActor private func window(_ view: some View) -> (NSWindow, NSView) {
    let host = NSHostingView(rootView: view)
    let window = NSWindow(
        contentRect: NSRect(x: -5000, y: -5000, width: 1000, height: 800),
        styleMask: [.borderless], backing: .buffered, defer: false)
    window.isReleasedWhenClosed = false
    window.contentView = host
    window.orderFrontRegardless()
    host.layoutSubtreeIfNeeded()
    return (window, host)
}

@MainActor private func pieces(
    _ base: String, _ host: NSView, take: @MainActor (MarkedText) -> Void
) async throws -> String {
    take(marked(base))
    for _ in 0..<10 {
        host.layoutSubtreeIfNeeded()
        host.displayIfNeeded()
        try await Task.sleep(for: .milliseconds(10))
    }
    var times: [Double] = []
    var grown = base
    for piece in 0..<20 {
        grown += piece % 5 == 4 ? "\n\nnext " : " and some more words"
        let new = marked(grown)
        let time = ContinuousClock().measure {
            take(new)
            RunLoop.main.run(until: Date())
            host.layoutSubtreeIfNeeded()
            host.displayIfNeeded()
        }
        times.append(Double(time.components.attoseconds) / 1e15)
        try await Task.sleep(for: .milliseconds(5))
    }
    times.sort()
    return String(format: "median %.1f ms, worst %.1f ms", times[10], times[19])
}

@MainActor private func chatFrame(rows: Int) throws -> ShellFrame {
    let file = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
        .deletingLastPathComponent().deletingLastPathComponent()
        .appendingPathComponent("Fixtures/screens/ChatWorking.json")
    var fixture = try #require(
        try JSONSerialization.jsonObject(with: Data(contentsOf: file)) as? [String: Any])
    var records = try #require(fixture["records"] as? [String: Any])
    var timelines = try #require(records["timelines"] as? [String: [[String: Any]]])
    var items = try #require(timelines["ses_made_up_1"]).map { item in
        var item = item
        if item["kind"] as? String == "step" { item["state"] = "done" }
        return item
    }
    let message = try #require(items.first { $0["kind"] as? String == "message" })
    var before: [[String: Any]] = []
    for row in 0..<rows {
        var one = message
        one["id"] = "itm_before_\(row)"
        one["at"] = "2026-12-08T09:00:00Z"
        one["run"] = nil
        one["text"] = [
            "text": text(600), "source": "you", "unseen": [Any](), "cut": false,
        ]
        before.append(one)
    }
    items = before + items
    timelines["ses_made_up_1"] = items
    records["timelines"] = timelines
    fixture["records"] = records
    return try JSONDecoder().decode(
        Fixture.self, from: JSONSerialization.data(withJSONObject: fixture)
    ).pictureFrame()
}

@Suite(.serialized) struct StreamMeasure {
    @MainActor @Test(.timeLimit(.minutes(5)), arguments: [1_000, 8_000, 30_000, 60_000])
    func aPieceAlone(size: Int) async throws {
        let base = text(size)
        let old = LiveText(marked(""))
        let (one, oldHost) = window(ScrollView { OldLive(live: old).frame(width: 760) })
        let was = try await pieces(base, oldHost) { old.take($0) }
        one.orderOut(nil)
        let new = LiveText(marked(""))
        let (two, newHost) = window(ScrollView { NewLive(live: new).frame(width: 760) })
        let now = try await pieces(base, newHost) { new.take($0) }
        two.orderOut(nil)
        print("MEASURE alone \(size) characters: whole \(was); in stretches \(now)")
    }

    @MainActor
    @Test(
        .timeLimit(.minutes(5)), arguments: [0, 100], [1_000, 30_000])
    func aPieceInAChat(rows: Int, size: Int) async throws {
        let frame = try chatFrame(rows: rows)
        let (shown, host) = window(ShellWindow.picture(of: frame))
        let session = SessionId(rawValue: "ses_made_up_1")
        let run = RunId(rawValue: "run_made_up_2")
        let said = try await pieces(text(size), host) { text in
            frame.source.store.writing.apply(
                WritingSignal(session: session, run: run, step: 40, text: text))
        }
        shown.orderOut(nil)
        print("MEASURE chat of \(rows) more rows, \(size) characters: \(said)")
    }
}
