// The talk's table makes only the rows near the window, gives each row the
// height its view wants, keeps the rows the owner reads in place as others
// come in or are measured above them, tells accessibility of the rows on
// screen alone, and says which rows are on screen.

import AppKit
import SwiftUI
import Testing

@testable import Design

/// A made-up talk: the height each row's view wants, oldest first.
@MainActor @Observable private final class MadeUpTalk {
    var heights: [CGFloat]
    /// The number of the oldest row. Rows that come in above make it
    /// smaller.
    var oldest = 0

    init(rows: Int, height: CGFloat) {
        heights = Array(repeating: height, count: rows)
    }

    var rows: [TalkRow] {
        heights.indices.map { at in
            TalkRow(id: "row \(oldest + at)", view: Color.clear.frame(height: heights[at]))
        }
    }

    /// Puts `count` rows of `height` above the oldest.
    func comeInAbove(_ count: Int, height: CGFloat) {
        oldest -= count
        heights = Array(repeating: height, count: count) + heights
    }
}

/// What the table said of the rows on screen, kept outside the talk so
/// hearing it draws nothing again.
@MainActor private final class Heard {
    var shown: Set<String> = []
}

/// The table in a window that is never shown, which lays it out as a shown
/// one does.
@MainActor private struct TableInAWindow {
    let talk: MadeUpTalk
    let heard = Heard()
    let window: NSWindow

    init(rows: Int, height: CGFloat) {
        talk = MadeUpTalk(rows: rows, height: height)
        window = NSWindow(
            contentRect: CGRect(x: 0, y: 0, width: 800, height: 600), styleMask: [.borderless],
            backing: .buffered, defer: false)
        window.isReleasedWhenClosed = false
        window.contentView = NSHostingView(rootView: MadeUpTable(talk: talk, heard: heard))
    }

    func table() throws -> NSTableView {
        func tables(in view: NSView) -> [NSTableView] {
            ((view as? NSTableView).map { [$0] } ?? []) + view.subviews.flatMap(tables)
        }
        return try #require(window.contentView.map(tables)?.first)
    }

    /// Where the row's top is, below the window's top.
    func top(of id: String) throws -> CGFloat {
        let table = try table()
        let at = try #require(try rowIds().firstIndex(of: id))
        return table.rect(ofRow: at).minY - table.visibleRect.minY
    }

    /// Puts the window's top `offset` points below the top of the row.
    func scroll(toRow id: String, offset: CGFloat) throws {
        let table = try table()
        let at = try #require(try rowIds().firstIndex(of: id))
        let clip = try #require(table.enclosingScrollView).contentView
        clip.scroll(to: NSPoint(x: 0, y: table.rect(ofRow: at).minY + offset))
        table.enclosingScrollView?.reflectScrolledClipView(clip)
    }

    /// The ids of the rows with any part in the window.
    func idsInTheWindow() throws -> Set<String> {
        let table = try table()
        let ids = try rowIds()
        return Set((Range(table.rows(in: table.visibleRect)) ?? 0..<0).map { ids[$0] })
    }

    /// How many rows have a view made for them.
    func rowsMade() throws -> Int {
        let table = try table()
        return (0..<table.numberOfRows).count {
            table.view(atColumn: 0, row: $0, makeIfNecessary: false) != nil
        }
    }

    private func rowIds() throws -> [String] {
        talk.heights.indices.map { "row \(talk.oldest + $0)" }
    }

    /// Lets the table draw what changed: the rows, their heights as their
    /// views give them, and the place kept after that.
    func settle() async throws {
        for _ in 0..<10 {
            window.contentView?.layoutSubtreeIfNeeded()
            window.displayIfNeeded()
            try await Task.sleep(for: .milliseconds(20))
        }
    }
}

/// The made-up talk's table.
private struct MadeUpTable: View {
    let talk: MadeUpTalk
    let heard: Heard

    var body: some View {
        TalkTable(rows: talk.rows) { heard.shown = $0 }
    }
}

@MainActor @Test func aLookByAccessibilityMakesOnlyTheRowsOnScreen() async throws {
    let page = TableInAWindow(rows: 5_000, height: 40)
    try await page.settle()
    let table = try page.table()
    // A look as VoiceOver or a UI test takes it: every element, all the
    // way down.
    func look(at element: Any, depth: Int) -> Int {
        guard depth > 0, let element = element as? any NSAccessibilityProtocol else { return 0 }
        let children = element.accessibilityChildren() ?? []
        return children.count + children.map { look(at: $0, depth: depth - 1) }.reduce(0, +)
    }
    _ = look(at: table, depth: 6)
    #expect(try page.rowsMade() < 40)
    #expect(table.accessibilityChildren()?.count == (try page.idsInTheWindow().count))
}

@MainActor @Test func eachRowIsAsTallAsItsViewAndFollowsIt() async throws {
    let page = TableInAWindow(rows: 20, height: 40)
    page.talk.heights[1] = 130
    try await page.settle()
    let table = try page.table()
    #expect(table.rect(ofRow: 0).height == 40)
    #expect(table.rect(ofRow: 1).height == 130)
    page.talk.heights[2] = 210
    try await page.settle()
    #expect(table.rect(ofRow: 2).height == 210)
    // A row in the window that grows moves only the rows under it.
    #expect(try page.top(of: "row 0") == 0)
}

@MainActor @Test func rowsThatComeInAboveLeaveTheWindowWhereItWas() async throws {
    let page = TableInAWindow(rows: 200, height: 40)
    try await page.settle()
    try page.scroll(toRow: "row 100", offset: 10)
    try await page.settle()
    page.talk.comeInAbove(50, height: 40)
    try await page.settle()
    #expect(try abs(page.top(of: "row 100") + 10) <= 1)
}

@MainActor @Test func aRowMeasuredAsItComesInAtTheTopLeavesTheWindowWhereItWas() async throws {
    let page = TableInAWindow(rows: 200, height: 40)
    try await page.settle()
    try page.scroll(toRow: "row 0", offset: 0)
    try await page.settle()
    // Rows above the window are not measured: they stand as tall as a
    // guess until they show.
    page.talk.comeInAbove(50, height: 30)
    try await page.settle()
    try page.scroll(toRow: "row 0", offset: -20)
    try await page.settle()
    #expect(try abs(page.top(of: "row 0") - 20) <= 1)
}

@MainActor @Test func theTableSaysWhichRowsAreOnScreen() async throws {
    let page = TableInAWindow(rows: 200, height: 40)
    try await page.settle()
    #expect(page.heard.shown == (try page.idsInTheWindow()))
    #expect(page.heard.shown.contains("row 0"))
    try page.scroll(toRow: "row 100", offset: 0)
    try await page.settle()
    #expect(page.heard.shown == (try page.idsInTheWindow()))
    #expect(page.heard.shown.contains("row 100"))
}
