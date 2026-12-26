// The talk's table makes only the rows near the window, gives each row the
// height its view wants under the page's settings and a view of its own,
// keeps the rows the owner reads in place as others come in or are
// measured above them, tells accessibility of the rows on screen alone,
// leads Tab through them, says which rows are on screen, goes where it is
// aimed, and goes to its end when told to.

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
    /// The line above the rows, as a chat's while older items can be read.
    /// A new one for each page that comes in.
    var lineAbove: String?
    /// The tests open the talk at its top unless they say otherwise.
    var follows = false
    var toEnd = 0
    var aim: TalkAim?
    /// The row whose view has a marked part, 310 points from its top.
    var rowWithAPart: String?

    init(rows: Int, height: CGFloat) {
        heights = Array(repeating: height, count: rows)
    }

    var rows: [TalkRow] {
        let line = lineAbove.map { [row($0, height: 40)] } ?? []
        return line
            + heights.indices.map { at in
                let id = "row \(oldest + at)"
                return id == rowWithAPart
                    ? TalkRow(id: id, view: Self.withAPart) : row(id, height: heights[at])
            }
    }

    /// A row that says its id to accessibility, as a chat's rows say their
    /// words.
    private func row(_ id: String, height: CGFloat) -> TalkRow {
        TalkRow(
            id: id,
            view: GrowsWithTheSettings(height: height)
                .accessibilityElement().accessibilityLabel(Text(verbatim: id)))
    }

    /// A row 620 points tall, its marked part 300 points from its top and
    /// 20 tall.
    private static var withAPart: some View {
        VStack(spacing: 0) {
            Color.clear.frame(height: 300)
            Color.clear.frame(height: 20).aimedInTheTalk()
            Color.clear.frame(height: 300)
        }
    }

    /// How much taller the page's settings make each row, as a bigger text
    /// size does.
    var growth: CGFloat = 0

    /// Puts `count` rows of `height` above the oldest.
    func comeInAbove(_ count: Int, height: CGFloat) {
        oldest -= count
        heights = Array(repeating: height, count: count) + heights
    }
}

extension EnvironmentValues {
    /// How much taller the made-up page's settings make each row.
    @Entry fileprivate var madeUpGrowth: CGFloat = 0
}

/// A row as tall as it is told, and taller by what the page's settings say.
private struct GrowsWithTheSettings: View {
    let height: CGFloat
    @Environment(\.madeUpGrowth) private var growth

    var body: some View {
        Color.clear.frame(height: height + growth)
    }
}

/// What the table said of the rows on screen, kept outside the talk so
/// hearing it draws nothing again.
@MainActor private final class Heard {
    var shown: Set<String> = [] {
        didSet { told += 1 }
    }
    /// How many times it was told.
    var told = 0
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
        window.contentView = NSHostingView(
            rootView: TableWithSettings(talk: talk, heard: heard))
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

    /// How far the talk's end is below the window's foot.
    func belowTheWindow() throws -> CGFloat {
        let table = try table()
        return table.frame.height - table.visibleRect.maxY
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
        talk.rows.map(\.id)
    }

    /// The view the table shows for the row.
    func cell(of id: String) throws -> NSView? {
        let at = try #require(try rowIds().firstIndex(of: id))
        return try table().view(atColumn: 0, row: at, makeIfNecessary: false)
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

/// The made-up talk's table under the page's settings. Only the settings
/// change when the growth does: the table and its rows stay as they were,
/// as a chat's do when its text size changes.
private struct TableWithSettings: View {
    let talk: MadeUpTalk
    let heard: Heard

    var body: some View {
        MadeUpTable(talk: talk, heard: heard).environment(\.madeUpGrowth, talk.growth)
    }
}

/// The made-up talk's table.
private struct MadeUpTable: View {
    let talk: MadeUpTalk
    let heard: Heard

    var body: some View {
        TalkTable(
            rows: talk.rows, follows: talk.follows, toEnd: talk.toEnd, aim: talk.aim
        ) { heard.shown = $0 }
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
    // Nor does the table offer a column, whose cells stand for every row
    // and make each row's view when asked what they say.
    #expect(table.accessibilityColumns()?.isEmpty ?? true)
    #expect(table.accessibilityVisibleColumns()?.isEmpty ?? true)
    // What the rows on screen say stands in the table itself, with no
    // group round each row that would say nothing.
    let cells = try page.idsInTheWindow().compactMap { try page.cell(of: $0) }
    #expect(!cells.isEmpty)
    #expect(cells.allSatisfy { !$0.isAccessibilityElement() })
    let children = table.accessibilityChildren() ?? []
    #expect(!children.contains { child in cells.contains { $0 === child as AnyObject } })
    let said = cells.map { $0.accessibilityChildren()?.count ?? 0 }.reduce(0, +)
    #expect(children.count == said)
}

@MainActor @Test func tabGoesThroughTheRowsOnScreenInTurnAndOnOutOfTheTable() async throws {
    let page = TableInAWindow(rows: 50, height: 40)
    try await page.settle()
    let table = try page.table()
    // What stands before the table and after it in the window's round.
    let before = NSView()
    let after = NSView()
    before.nextKeyView = table
    table.nextKeyView = after
    let range = Range(table.rows(in: table.visibleRect)) ?? 0..<0
    let frames = range.compactMap { table.rowView(atRow: $0, makeIfNecessary: false) }
    let cells = range.compactMap { table.view(atColumn: 0, row: $0, makeIfNecessary: false) }
    #expect(frames.count > 2)
    #expect(cells.count == frames.count)
    #expect(table.nextKeyView === cells.first)
    for (frame, next) in zip(frames, cells.dropFirst()) {
        #expect(frame.nextKeyView === next)
    }
    #expect(frames.last?.nextKeyView === after)
    // Shift-Tab goes into the row above, from the last row into the
    // table, and out before the first.
    for (frame, above) in zip(frames.dropFirst(), frames) {
        let back = try #require(frame.previousKeyView)
        #expect(back === above || back.isDescendant(of: above))
    }
    let last = try #require(frames.last)
    let backIn = try #require(table.previousKeyView)
    #expect(backIn === last || backIn.isDescendant(of: last))
    #expect(frames.first?.previousKeyView === before)
}

/// A view that takes the keyboard, as a row's button or field does.
private final class TakesTheKeyboard: NSView {
    override var acceptsFirstResponder: Bool { true }
}

@MainActor @Test func aRowIsAStopOfTabOnlyWhenItsOwnRoundHoldsOne() async throws {
    let page = TableInAWindow(rows: 50, height: 40)
    try await page.settle()
    let table = try page.table()
    let range = Range(table.rows(in: table.visibleRect)) ?? 0..<0
    let cells = range.compactMap { table.view(atColumn: 0, row: $0, makeIfNecessary: false) }
    try #require(cells.count > 3)
    // A view that takes the keyboard in the second row's round.
    let inside = TakesTheKeyboard(frame: CGRect(x: 0, y: 0, width: 10, height: 10))
    cells[1].addSubview(inside)
    cells[1].nextKeyView = inside
    // One in the third row's round, but outside the row.
    let outside = TakesTheKeyboard(frame: CGRect(x: 0, y: 0, width: 10, height: 10))
    table.addSubview(outside)
    cells[2].nextKeyView = outside
    #expect(cells[1].canBecomeKeyView)
    #expect(!cells[2].canBecomeKeyView)
    #expect(!cells[0].canBecomeKeyView)
    #expect(!cells[3].canBecomeKeyView)
}

@MainActor @Test func eachRowFollowsAChangeOfThePagesSettings() async throws {
    let page = TableInAWindow(rows: 20, height: 40)
    try await page.settle()
    let table = try page.table()
    #expect(table.rect(ofRow: 0).height == 40)
    page.talk.growth = 30
    try await page.settle()
    #expect(table.rect(ofRow: 0).height == 70)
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
    // Rows far down stand at a guess until they are made, and the row a
    // window opens inside keeps the rows under it in place as it is
    // measured, so the window goes there twice.
    for _ in 0..<2 {
        try page.scroll(toRow: "row 100", offset: 10)
        try await page.settle()
    }
    #expect(try abs(page.top(of: "row 100") + 10) <= 1)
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

@MainActor @Test func theLineAboveTheRowsGivesWayWithoutMovingThem() async throws {
    let page = TableInAWindow(rows: 200, height: 40)
    page.talk.lineAbove = "line before row 0"
    try await page.settle()
    try page.scroll(toRow: "line before row 0", offset: 0)
    try await page.settle()
    page.talk.lineAbove = "line before row -50"
    page.talk.comeInAbove(50, height: 40)
    try await page.settle()
    #expect(try abs(page.top(of: "row 0") - 40) <= 1)
}

@MainActor @Test func eachRowKeepsItsOwnViewWhileItIsAway() async throws {
    let page = TableInAWindow(rows: 200, height: 40)
    try await page.settle()
    let first = try #require(try page.cell(of: "row 0"))
    try page.scroll(toRow: "row 150", offset: 0)
    try await page.settle()
    #expect(try page.cell(of: "row 150") !== first)
    try page.scroll(toRow: "row 0", offset: 0)
    try await page.settle()
    #expect(try page.cell(of: "row 0") === first)
}

@MainActor @Test func anAimAtARowsTopHoldsItThereAsRowsAreMeasured() async throws {
    let page = TableInAWindow(rows: 200, height: 40)
    try await page.settle()
    page.talk.aim = TalkAim(row: "row 100", place: .top)
    try await page.settle()
    #expect(try abs(page.top(of: "row 100")) <= 1)
    // Rows that come in above it, which stand as tall as a guess until they
    // are measured, leave it there.
    page.talk.comeInAbove(30, height: 30)
    try await page.settle()
    #expect(try abs(page.top(of: "row 100")) <= 1)
}

@MainActor @Test func anAimAtARowsMiddlePutsItInTheMiddleOfTheWindow() async throws {
    let page = TableInAWindow(rows: 200, height: 40)
    page.talk.heights[100] = 200
    try await page.settle()
    page.talk.aim = TalkAim(row: "row 100", place: .middle)
    try await page.settle()
    // The window is 600 tall: the row's middle, 100 below its top, at 300.
    #expect(try abs(page.top(of: "row 100") - 200) <= 1)
}

@MainActor @Test func anAimAtAMarkedPartPutsThePartInTheMiddleOfTheWindow() async throws {
    let page = TableInAWindow(rows: 200, height: 40)
    page.talk.rowWithAPart = "row 100"
    try await page.settle()
    page.talk.aim = TalkAim(row: "row 100", place: .markedPart)
    try await page.settle()
    // The part's middle is 310 below the row's top, and stands at 300.
    #expect(try abs(page.top(of: "row 100") + 10) <= 1)
}

@MainActor @Test func theOwnersScrollEndsAnAim() async throws {
    let page = TableInAWindow(rows: 200, height: 40)
    try await page.settle()
    page.talk.aim = TalkAim(row: "row 100", place: .top)
    try await page.settle()
    try page.scroll(toRow: "row 50", offset: 0)
    try await page.settle()
    page.talk.heights[100] = 90
    try await page.settle()
    #expect(try abs(page.top(of: "row 50")) <= 1)
}

@MainActor @Test func aTalkThatDoesNotFollowGoesToItsEndWhenToldTo() async throws {
    let page = TableInAWindow(rows: 200, height: 40)
    try await page.settle()
    #expect(try page.belowTheWindow() > 1_000)
    page.talk.toEnd += 1
    try await page.settle()
    #expect(try abs(page.belowTheWindow()) <= 1)
    // The end stays in view as a row comes in, until the owner scrolls.
    page.talk.heights.append(40)
    try await page.settle()
    #expect(try abs(page.belowTheWindow()) <= 1)
}

@MainActor @Test func aShorterTalkThatPullsTheWindowUpLeavesTheAimHeld() async throws {
    let page = TableInAWindow(rows: 200, height: 40)
    try await page.settle()
    page.talk.aim = TalkAim(row: "row 150", place: .top)
    try await page.settle()
    // The talk ends above the window's foot, and AppKit pulls the window up.
    page.talk.heights.removeLast(40)
    try await page.settle()
    page.talk.heights += Array(repeating: 40, count: 40)
    try await page.settle()
    #expect(try abs(page.top(of: "row 150")) <= 1)
}

@MainActor @Test func theTableSaysWhichRowsAreOnScreenAgainAtEachUpdate() async throws {
    let page = TableInAWindow(rows: 200, height: 40)
    try await page.settle()
    let told = page.heard.told
    // A row far below the window changes: the rows on screen stay the same,
    // but the caller's facts about them may have changed with it.
    page.talk.heights[150] = 50
    try await page.settle()
    #expect(page.heard.told > told)
}
