// Return in the search opens the marked row, with no arrow pressed first, also
// when the service answered some time after the last letter was typed: the field
// must not go by the rows there were as the words last changed.

import AppKit
import Foundation
import LinkRecords
import SwiftUI
import TestKit
import Testing

@testable import Core
@testable import Screens

private let search = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent()  // ScreensTests
    .deletingLastPathComponent()  // Tests
    .deletingLastPathComponent()
    .appendingPathComponent("Fixtures/screens/Search.json")

/// The search's picture before anything is typed or answered, and the answer
/// its service gives to "phone".
@MainActor private func openedSearch() throws -> (ShellFrame, HeldAnswer) {
    let data = try Data(contentsOf: search)
    var fixture = try #require(try JSONSerialization.jsonObject(with: data) as? [String: Any])
    let reads = try JSONDecoder().decode(Fixture.self, from: data).reads
    let read = try #require(reads.first { $0.method == Calls.searchFind.row.name })
    guard case .result(let result) = read.answer else { throw CocoaError(.coderInvalidValue) }
    fixture["reads"] = [Any]()
    fixture["local"] = [String: Any]()
    let left = try JSONSerialization.data(withJSONObject: fixture)
    return (
        try JSONDecoder().decode(Fixture.self, from: left).pictureFrame(),
        HeldAnswer(method: read.method, params: read.params ?? [:], answer: .result(result))
    )
}

@MainActor private func pressReturn(in window: NSWindow) throws {
    let event = try #require(
        NSEvent.keyEvent(
            with: .keyDown, location: .zero, modifierFlags: [],
            timestamp: ProcessInfo.processInfo.systemUptime, windowNumber: window.windowNumber,
            context: nil, characters: "\r", charactersIgnoringModifiers: "\r",
            isARepeat: false, keyCode: 36))
    window.sendEvent(event)
}

@MainActor private func fields(in view: NSView) -> [NSTextField] {
    ((view as? NSTextField).map { [$0] } ?? []) + view.subviews.flatMap(fields)
}

/// The search's own context, which says when the search has worked out a row
/// that leads to one route: its rows are no views of AppKit's to look for.
@MainActor private final class RowsWorkedOut {
    private var routes: [Route] = []

    func has(_ route: Route) -> Bool { routes.contains(route) }

    func watching(_ context: ScreenContext) -> ScreenContext {
        ScreenContext(
            source: context.source, acts: context.acts, navigation: context.navigation,
            state: context.state, lamp: context.lamp, zone: context.zone, now: context.now,
            partViews: context.partViews, local: context.local,
            opens: { route in
                self.routes.append(route)
                return context.opens(route)
            }, macZone: context.macZone, services: context.services)
    }
}

@MainActor @Test(.timeLimit(.minutes(2)))
func returnOpensTheFirstRowWhenTheAnswerCameAfterTheWords() async throws {
    let (frame, answer) = try openedSearch()
    let context = ShellWindow.picture(of: frame).context
    let rows = RowsWorkedOut()
    let host = NSHostingView(
        rootView: SearchView(context: rows.watching(context)).frame(width: 1000, height: 700))
    // Far off every screen, and with no title bar: AppKit moves a window that
    // has one onto the screen, in front of whoever is working on this Mac.
    let window = NSWindow(
        contentRect: NSRect(x: -5000, y: -5000, width: 1000, height: 700),
        styleMask: [.borderless], backing: .buffered, defer: false)
    window.isReleasedWhenClosed = false
    window.contentView = host
    window.orderFrontRegardless()
    defer { window.orderOut(nil) }

    /// Lets the view draw until it holds, or gives up. A busy Mac, running
    /// every test at once, may take many seconds to draw.
    func draws(within wait: Duration, until holds: () -> Bool) async throws -> Bool {
        let end = ContinuousClock.now + wait
        while !holds() {
            guard ContinuousClock.now < end else { return false }
            host.layoutSubtreeIfNeeded()
            try await Task.sleep(for: .milliseconds(20))
        }
        return true
    }

    /// The field's keyboard. A window that another test opens at the same time
    /// can take it from this one, and then it is given back.
    func keyboard() throws -> NSTextView {
        if !(window.firstResponder is NSTextView) {
            window.makeFirstResponder(fields(in: host).first)
        }
        return try #require(window.firstResponder as? NSTextView)
    }

    try #require(await draws(within: .seconds(50)) { !fields(in: host).isEmpty })
    let nowhere = NSRange(location: NSNotFound, length: 0)
    try keyboard().insertText("phone", replacementRange: nowhere)
    // The words' read goes out, so the view has drawn them with no answer.
    let asked = { frame.source.loader.entries.keys.contains { $0.call == answer.method } }
    try #require(await draws(within: .seconds(50), until: asked))
    #expect(frame.navigation.current == .home)

    frame.source.loader.holdAnswers([answer])
    let params = try #require(searchParams("phone"))
    let first = try #require(
        searchState(
            words: "phone", answer: frame.source.loader.state(Calls.searchFind, params),
            store: frame.source.store, now: context.now(), zone: context.zone,
            opens: context.opens
        ).openings.first)
    try #require(await draws(within: .seconds(50)) { rows.has(first) })
    // Time for what was worked out to reach the screen.
    _ = try await draws(within: .milliseconds(200)) { false }

    // Once: a second press would open the row also when the first was lost.
    _ = try keyboard()
    try pressReturn(in: window)
    #expect(try await draws(within: .seconds(10)) { frame.navigation.current == first })
}
