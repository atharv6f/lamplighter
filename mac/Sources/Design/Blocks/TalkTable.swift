// A chat's talk as an AppKit table, which makes only the rows near the
// window. SwiftUI's own stacks keep every row they made laid out, with its
// hover, cursor and tracking areas, and a chat of thousands of items lost
// its frames to them as it scrolled. Each row here is still a SwiftUI view,
// in a hosting view of its own.

import AppKit
import SwiftUI

/// One row of the talk: what tells it from the other rows, and its view.
public struct TalkRow {
    /// What tells the row from the others.
    public let id: String
    /// What the row shows.
    public let view: AnyView

    /// A row with `id`, which no other row of the talk has.
    public init(id: String, view: some View) {
        self.id = id
        self.view = AnyView(view)
    }
}

/// The talk's rows in an AppKit table, in a scroll view of their own.
///
/// Callers can rely on this:
/// - Only the rows in or near the window are made.
/// - A row is as tall as its view wants to be at the table's width, and
///   follows its view as it grows or shrinks.
/// - Rows that come in above the window, rows above it that change height,
///   and a row measured as it comes in at the window's top leave the rows
///   in the window where they were. A row in the window that changes height
///   moves only the rows under it.
/// - Accessibility is told only of the rows on screen, so a look at the
///   talk by VoiceOver or a UI test makes no other row.
/// - `shown` hears the ids of the rows with any part on screen each time
///   they change, and at each update of the rows.
/// - While `follows`, the talk opens at its end, and the end stays in view
///   as rows come in or grow and as the window changes height, until the
///   owner scrolls away from it. Once the owner scrolls back to it, it
///   stays again.
/// - Each change of `toEnd` brings the owner to the end, whether the talk
///   follows or not, and the end stays in view until the owner scrolls.
/// - Each change of `aim` scrolls to the place it names, and holds the
///   place there as rows near it are measured, until the owner scrolls.
/// - `farFromTheEnd` hears whether a way back to the end is needed: the
///   talk follows, the owner scrolled away, and more than a line or so of
///   the talk is below the window.
public struct TalkTable: NSViewRepresentable {
    let rows: [TalkRow]
    let follows: Bool
    let toEnd: Int
    let aim: TalkAim?
    let shown: (Set<String>) -> Void
    let farFromTheEnd: (Bool) -> Void

    /// The table of `rows`, oldest first.
    public init(
        rows: [TalkRow], follows: Bool = true, toEnd: Int = 0, aim: TalkAim? = nil,
        shown: @escaping (Set<String>) -> Void = { _ in },
        farFromTheEnd: @escaping (Bool) -> Void = { _ in }
    ) {
        self.rows = rows
        self.follows = follows
        self.toEnd = toEnd
        self.aim = aim
        self.shown = shown
        self.farFromTheEnd = farFromTheEnd
    }

    /// What keeps the rows and their heights.
    public func makeCoordinator() -> TalkTableRows {
        TalkTableRows(rule: TalkEndRule(follows: follows, toEnd: toEnd, aim: aim))
    }

    /// The table of one column, with no header, in its scroll view.
    public func makeNSView(context: Context) -> NSScrollView {
        let variant = ProcessInfo.processInfo.environment["DIAG_VARIANT"] ?? ""
        let table: NSTableView = variant == "nr" ? TalkTableViewNotResponsive() : TalkTableView()
        let column = NSTableColumn(identifier: NSUserInterfaceItemIdentifier("talk"))
        column.resizingMask = .autoresizingMask
        table.addTableColumn(column)
        table.columnAutoresizingStyle = .uniformColumnAutoresizingStyle
        table.headerView = nil
        table.style = .plain
        table.intercellSpacing = .zero
        table.backgroundColor = .clear
        table.selectionHighlightStyle = .none
        table.dataSource = context.coordinator
        table.delegate = context.coordinator
        let scroll = NSScrollView()
        scroll.documentView = table
        scroll.drawsBackground = false
        scroll.hasVerticalScroller = true
        // Tab passes the scroller, as it passed a stack's: it is moved by
        // the rows' own keys and shows no ring.
        scroll.verticalScroller?.refusesFirstResponder = true
        scroll.autohidesScrollers = true
        if variant == "noscroller" { scroll.hasVerticalScroller = false }
        if variant != "nowatch" { context.coordinator.watch(table, in: scroll) }
        return scroll
    }

    /// Hands the table the rows and the rules as they are now.
    public func updateNSView(_ scroll: NSScrollView, context: Context) {
        TalkCell.count("updateNSView")
        TalkCell.note("updateNSView textScale=\(context.environment.textScale) rows=\(rows.count)")
        context.coordinator.shown = shown
        context.coordinator.farFromTheEnd = farFromTheEnd
        context.coordinator.update(
            rows: rows, settings: context.environment,
            end: TalkEndRule(follows: follows, toEnd: toEnd, aim: aim))
    }
}

/// A place in the talk to scroll to.
public struct TalkAim: Equatable, Sendable {
    /// Where in the row the window goes.
    public enum Place: Equatable, Sendable {
        /// The row's top at the window's top.
        case top
        /// The row in the middle of the window.
        case middle
        /// The part of the row marked with `aimedInTheTalk()` in the middle
        /// of the window, or the row's top until the part is laid out.
        case markedPart
    }

    /// The id of the row.
    public let row: String
    /// Where in it.
    public let place: Place

    /// The place `place` of the row `row`.
    public init(row: String, place: Place) {
        self.row = row
        self.place = place
    }
}

extension View {
    /// Marks the part of a talk's row that an aim at the row's marked part
    /// brings into the middle of the window.
    public func aimedInTheTalk() -> some View {
        modifier(AimedPart())
    }
}

/// The part's place in its row, told to the table.
private struct AimedPart: ViewModifier {
    @Environment(\.talkPartPlaced) private var placed

    func body(content: Content) -> some View {
        content.onGeometryChange(for: CGRect.self) {
            $0.frame(in: .named(talkRowSpace))
        } action: { frame in
            guard let placed else { return }
            placed.table?.partPlaced(in: placed.row, at: frame)
        }
    }
}

/// The row a marked part is in, and the table to tell where it is. Two are
/// the same when they name the same row of the same table, so a row drawn
/// again with the same one changes nothing that reads it.
private struct PartHearer: Equatable {
    let row: String
    weak var table: TalkTableRows?

    static func == (one: PartHearer, other: PartHearer) -> Bool {
        one.row == other.row && one.table === other.table
    }
}

extension EnvironmentValues {
    /// Hears where in its row the part an aim names is.
    @Entry fileprivate var talkPartPlaced: PartHearer? = nil
}

/// The name of a row's own space, from its top, for the place of its
/// marked part.
private let talkRowSpace = "talkRow"

/// What the table follows and where it is told to go.
struct TalkEndRule {
    let follows: Bool
    let toEnd: Int
    let aim: TalkAim?
}

/// The table's rows, their heights, and the place of its window.
@MainActor public final class TalkTableRows: NSObject, NSTableViewDataSource, NSTableViewDelegate {
    var shown: (Set<String>) -> Void = { _ in }
    var farFromTheEnd: (Bool) -> Void = { _ in }
    private weak var table: NSTableView?
    private var rows: [TalkRow] = []
    /// The page's settings, which each row is handed.
    private var settings = EnvironmentValues()
    /// Where each row is, by its id.
    private var places: [String: Int] = [:]
    /// Each row's height as its view last gave it. A row is measured only
    /// once it is made, so only rows near the window ever are.
    private var heights: [String: CGFloat] = [:]
    /// Where each row's marked part is, from the row's top.
    private var parts: [String: CGRect] = [:]
    private var rowsOnScreen: Set<String> = []
    /// Each made row's hosting view, by row id. A row keeps its own, and
    /// with it what its view holds, such as a part the owner opened, while
    /// it is away from the window: a view the table handed to another row
    /// would carry that row's state there. The ones used longest ago go
    /// once there are more than `keptCells`.
    private var cells: [String: TalkCell] = [:]
    /// The ids of the rows in `cells`, the one used longest ago first.
    private var cellsUsed: [String] = []
    private let keptCells = 300
    /// The rule as the table was last given it. The first is known from
    /// the start, since the table lays out, and is placed, before its first
    /// update.
    private var rule: TalkEndRule
    /// Whether the owner is at the end. Only their own scroll, or the table
    /// being told to go there, changes it. Where the window stands does not
    /// tell: a row that grows moves the end out of the window with no hand
    /// on it.
    private var ownerIsAtTheEnd = true
    /// Whether the aim still holds the window, which it does until the
    /// owner scrolls.
    private var aimHolds: Bool
    /// Whether the table was told to go to the end, which holds the end in
    /// view, though the talk does not follow, until the owner scrolls.
    private var endAsked = false
    private var farTold = false
    /// Where the window's top was the last time it moved, and the talk's
    /// height then, and whether this code is moving it now: a move it did
    /// not make is the owner's.
    private var lastTop: CGFloat = 0
    private var lastHeight: CGFloat = 0
    private var movingByCode = false
    /// How tall a row stands until its view is measured.
    private let guess: CGFloat = 80

    /// Starts with the rule the table is first given: an aim it opens with
    /// holds.
    init(rule: TalkEndRule) {
        self.rule = rule
        aimHolds = rule.aim != nil
        super.init()
    }

    /// Starts on `table`, and hears each move of the window over it and
    /// each change of its size or of the table's.
    func watch(_ table: NSTableView, in scroll: NSScrollView) {
        self.table = table
        TalkCell.startBeats(table: table)
        let clip = scroll.contentView
        clip.postsBoundsChangedNotifications = true
        clip.postsFrameChangedNotifications = true
        table.postsFrameChangedNotifications = true
        let center = NotificationCenter.default
        center.addObserver(
            self, selector: #selector(windowMoved), name: NSView.boundsDidChangeNotification,
            object: clip)
        for resized in [clip, table] {
            center.addObserver(
                self, selector: #selector(sizeChanged), name: NSView.frameDidChangeNotification,
                object: resized)
        }
    }

    /// Takes the rows and the rules as they are now. Only what changed is
    /// drawn again: a reload of every row at each change of the talk would
    /// cost a long talk its frames.
    func update(rows new: [TalkRow], settings: EnvironmentValues, end: TalkEndRule) {
        TalkCell.count("update")
        guard let table else { return }
        self.settings = settings
        let kept = topRows(in: table)
        let before = rows.map(\.id)
        let after = new.map(\.id)
        rows = new
        places = Dictionary(after.enumerated().map { ($1, $0) }) { first, _ in first }
        withoutAnimation {
            if after == before {
                redrawMade(in: table)
            } else if after.count > before.count, after.suffix(before.count).elementsEqual(before) {
                table.insertRows(
                    at: IndexSet(integersIn: 0..<(after.count - before.count)), withAnimation: [])
                redrawMade(in: table)
            } else if after.count > before.count, after.prefix(before.count).elementsEqual(before) {
                table.insertRows(
                    at: IndexSet(integersIn: before.count..<after.count), withAnimation: [])
                redrawMade(in: table)
            } else {
                table.reloadData()
            }
        }
        keep(kept, in: table)
        take(end)
        place(table)
        // The rows on screen are told at each update, though they may be the
        // same rows: the caller's own facts about them may have changed.
        rowsOnScreen = idsOnScreen(in: table)
        shown(rowsOnScreen)
    }

    /// Takes the rule: a new count to the end brings the owner there, and a
    /// new aim holds the window.
    private func take(_ end: TalkEndRule) {
        if end.toEnd != rule.toEnd {
            ownerIsAtTheEnd = true
            endAsked = true
            aimHolds = false
        }
        if end.aim != rule.aim { aimHolds = end.aim != nil }
        rule = end
    }

    /// One row of the table for each row of the talk.
    public func numberOfRows(in tableView: NSTableView) -> Int {
        rows.count
    }

    /// The row's height as its view last gave it, or a guess before then.
    public func tableView(_ tableView: NSTableView, heightOfRow row: Int) -> CGFloat {
        heights[rows[row].id] ?? guess
    }

    /// No row is picked: a talk is read, not chosen from.
    public func tableView(_ tableView: NSTableView, shouldSelectRow row: Int) -> Bool {
        false
    }

    /// The row's frame, which leads Tab on from the row to the next.
    public func tableView(_ tableView: NSTableView, rowViewForRow row: Int) -> NSTableRowView? {
        // The table keeps frames that scroll away, under their kind, for
        // the rows that come in.
        if let kept = tableView.makeView(withIdentifier: TalkRowView.kind, owner: nil) {
            return kept as? TalkRowView
        }
        let made = TalkRowView()
        made.identifier = TalkRowView.kind
        return made
    }

    /// The row's view, in the row's own hosting view.
    public func tableView(
        _ tableView: NSTableView, viewFor tableColumn: NSTableColumn?, row: Int
    ) -> NSView? {
        let id = rows[row].id
        Self.noteIfFar(row: row, in: tableView)
        let cell = cells[id] ?? TalkCell()
        cells[id] = cell
        cell.rootView = measured(rows[row])
        used(id)
        return cell
    }

    nonisolated(unsafe) static var farTold = 0

    /// Throwaway: who makes a row far from the window.
    static func noteIfFar(row: Int, in table: NSTableView) {
        let near = table.visibleRect.insetBy(dx: 0, dy: -3_000)
        guard !near.intersects(table.rect(ofRow: row)), farTold < 6 else { return }
        farTold += 1
        TalkCell.note(
            "far row \(row) made, visible \(table.visibleRect), stack:\n"
                + Thread.callStackSymbols.prefix(40).joined(separator: "\n"))
    }

    /// Notes the row's hosting view as the one used last, and lets go of
    /// the ones used longest ago that are out of the window.
    private func used(_ id: String) {
        cellsUsed.removeAll { $0 == id }
        cellsUsed.append(id)
        while cellsUsed.count > keptCells,
            let oldest = cellsUsed.first, cells[oldest]?.superview == nil
        {
            cellsUsed.removeFirst()
            cells[oldest] = nil
        }
    }

    /// The row's view, handed the page's settings, which a hosting view of
    /// its own would not see, such as the ground or the text size. It gives
    /// its height, and where its marked part is, whenever they change.
    private func measured(_ row: TalkRow) -> AnyView {
        var settings = self.settings
        settings.talkPartPlaced = PartHearer(row: row.id, table: self)
        return AnyView(
            row.view
                .environment(\.self, settings)
                .fixedSize(horizontal: false, vertical: true)
                .onGeometryChange(for: CGFloat.self) {
                    $0.size.height
                } action: { [weak self] in
                    self?.heightChanged(of: row.id, to: $0)
                }
                .frame(maxHeight: .infinity, alignment: .top)
                .coordinateSpace(.named(talkRowSpace)))
    }

    /// Hands the rows that are made their views as they are now. Rows just
    /// out of the window may be made too, and the table shows them again
    /// as they are, without asking for them.
    private func redrawMade(in table: NSTableView) {
        table.enumerateAvailableRowViews { rowView, row in
            guard self.rows.indices.contains(row),
                let cell = rowView.view(atColumn: 0) as? TalkCell
            else { return }
            cell.rootView = self.measured(self.rows[row])
        }
    }

    /// Gives a row the height its view now has. The table hears of it once
    /// this layout pass is over, since a table that changes its rows'
    /// heights while it lays them out draws them in the wrong places.
    private func heightChanged(of id: String, to height: CGFloat) {
        let height = ceil(height)
        let before = heights[id]
        guard before != height else { return }
        TalkCell.sample("heightChanged \(id) \(before ?? -1) -> \(height)")
        heights[id] = height
        Task { @MainActor [weak self] in self?.noteHeight(of: id, first: before == nil) }
    }

    /// Lays the rows out with the row's new height. A row the owner reads
    /// grows downward and moves only the rows under it, as a reply does
    /// while it comes in. A row wholly above the window, or one measured for
    /// the first time as it comes in at the window's top, would move the
    /// rows in the window instead, so the window moves with them.
    private func noteHeight(of id: String, first: Bool) {
        TalkCell.sample("noteHeight \(id) first=\(first) height=\(heights[id] ?? -1)")
        guard let table, let at = places[id] else { return }
        let was = table.rect(ofRow: at)
        let window = table.visibleRect
        withoutAnimation {
            table.noteHeightOfRows(withIndexesChanged: IndexSet(integer: at))
        }
        if was.minY < window.minY, first || was.maxY <= window.minY {
            scroll(table, to: window.minY + table.rect(ofRow: at).height - was.height)
        }
        place(table)
    }

    /// Keeps where the row's marked part is, and goes there again while an
    /// aim at it holds. The table hears of it once this layout pass is over.
    fileprivate func partPlaced(in id: String, at frame: CGRect) {
        guard parts[id] != frame else { return }
        parts[id] = frame
        guard aimHolds, rule.aim?.row == id else { return }
        Task { @MainActor [weak self] in
            guard let self, let table = self.table else { return }
            self.place(table)
        }
    }

    /// Puts the window where the aim or the end calls for, if either does.
    private func place(_ table: NSTableView) {
        TalkCell.count("place")
        if aimHolds, let aim = rule.aim {
            go(to: aim, in: table)
        } else if rule.follows || endAsked, ownerIsAtTheEnd {
            scroll(table, to: endTop(of: table))
        }
        tellFarFromTheEnd()
    }

    private func go(to aim: TalkAim, in table: NSTableView) {
        guard let at = places[aim.row] else { return }
        let row = table.rect(ofRow: at)
        let middle = table.visibleRect.height / 2
        let top =
            switch aim.place {
            case .top: row.minY
            case .middle: row.midY - middle
            case .markedPart: parts[aim.row].map { row.minY + $0.midY - middle } ?? row.minY
            }
        scroll(table, to: min(max(top, 0), endTop(of: table)))
    }

    /// Where the window's top stands when its foot is at the talk's end.
    private func endTop(of table: NSTableView) -> CGFloat {
        max(table.frame.height - table.visibleRect.height, 0)
    }

    /// Whether the window shows the talk's end, within a point, since a
    /// window's sizes are rounded to pixels.
    private func showsTheEnd(_ table: NSTableView) -> Bool {
        table.visibleRect.maxY >= table.frame.height - 1
    }

    /// The row at the top of the window and the one under it, each with
    /// how far the window's top is below the row's. The one under it keeps
    /// the place when the top row goes, as a line above the rows does when
    /// an older page comes in.
    private func topRows(in table: NSTableView) -> [(id: String, offset: CGFloat)] {
        let window = table.visibleRect
        let at = table.row(at: NSPoint(x: window.midX, y: window.minY))
        return [at, at + 1].filter(rows.indices.contains).map {
            (rows[$0].id, window.minY - table.rect(ofRow: $0).minY)
        }
    }

    /// Scrolls so that the first of the rows that is still there stands
    /// where it stood against the window's top.
    private func keep(_ kept: [(id: String, offset: CGFloat)], in table: NSTableView) {
        guard let row = kept.first(where: { places[$0.id] != nil }), let at = places[row.id]
        else { return }
        scroll(table, to: table.rect(ofRow: at).minY + row.offset)
    }

    /// Puts the window's top at `top` in the table.
    private func scroll(_ table: NSTableView, to top: CGFloat) {
        guard top != table.visibleRect.minY, let scroll = table.enclosingScrollView else { return }
        let clip = scroll.contentView
        movingByCode = true
        clip.scroll(to: NSPoint(x: clip.bounds.minX, y: top))
        scroll.reflectScrolledClipView(clip)
        movingByCode = false
        lastTop = clip.bounds.minY
    }

    /// A move of the window that this code did not make is the owner's: by
    /// the wheel, the scroll bar, the keys or VoiceOver. It ends an aim, and
    /// the end is followed again only if the owner is back at it.
    @objc private func windowMoved() {
        TalkCell.count("windowMoved")
        if let table, let clip = table.enclosingScrollView?.contentView {
            TalkCell.sample(
                "windowMoved y=\(clip.bounds.minY) byCode=\(movingByCode) tableHeight=\(table.frame.height)"
            )
        }
        guard let table, let clip = table.enclosingScrollView?.contentView else { return }
        if !movingByCode, clip.bounds.minY != lastTop, !pulledUpByAShorterTalk(table) {
            aimHolds = false
            endAsked = false
            ownerIsAtTheEnd = showsTheEnd(table)
        }
        lastTop = clip.bounds.minY
        lastHeight = table.frame.height
        tellRowsOnScreen()
        tellFarFromTheEnd()
    }

    /// Whether the window moved because the talk got shorter than where it
    /// stood: AppKit then pulls it up to the new end, with no hand on it.
    private func pulledUpByAShorterTalk(_ table: NSTableView) -> Bool {
        table.frame.height < lastHeight && showsTheEnd(table)
    }

    /// The window, or the talk, changed height: a line came under the
    /// composer, or rows came in or grew. It may show other rows, as it
    /// does once it is first laid out.
    @objc private func sizeChanged() {
        TalkCell.count("sizeChanged")
        if let table, let clip = table.enclosingScrollView?.contentView {
            TalkCell.sample(
                "sizeChanged tableHeight=\(table.frame.height) clipHeight=\(clip.frame.height) y=\(clip.bounds.minY)"
            )
        }
        guard let table else { return }
        place(table)
        tellRowsOnScreen()
    }

    /// Tells `farFromTheEnd` when the need for a way back to the end
    /// changes. It hears of it once this update is over, since it changes
    /// the page around the table.
    private func tellFarFromTheEnd() {
        guard let table else { return }
        let far =
            rule.follows && !ownerIsAtTheEnd
            && table.frame.height - table.visibleRect.maxY > 40
        guard far != farTold else { return }
        farTold = far
        let tell = farFromTheEnd
        Task { @MainActor in tell(far) }
    }

    /// Tells `shown` of the rows on screen, when they are not the ones it
    /// heard of last.
    private func tellRowsOnScreen() {
        guard let table else { return }
        let now = idsOnScreen(in: table)
        guard now != rowsOnScreen else { return }
        rowsOnScreen = now
        shown(now)
    }

    /// The ids of the rows with any part in the window.
    private func idsOnScreen(in table: NSTableView) -> Set<String> {
        let range = Range(table.rows(in: table.visibleRect)) ?? 0..<0
        return Set(range.filter(rows.indices.contains).map { rows[$0].id })
    }

    /// Changes the table at once, with no slide: a slide of the rows would
    /// show them moving under the owner's eyes.
    private func withoutAnimation(_ change: () -> Void) {
        NSAnimationContext.runAnimationGroup { context in
            context.duration = 0
            change()
        }
    }
}

/// The hosting view of one row. The table sets its frame, so it adds no
/// size of its own to the layout. It is no accessibility element of its
/// own: a group round each row would say nothing, which the accessibility
/// audit counts as a fault, so what the row's view says stands in the
/// table, as a stack's rows stood in the stack.
final class TalkCell: NSHostingView<AnyView> {
    convenience init() {
        self.init(rootView: AnyView(EmptyView()))
        sizingOptions = []
        Self.watchKeys()
    }

    nonisolated(unsafe) static var keysWatched = false

    /// Throwaway: after each key, notes where the keyboard went.
    static func watchKeys() {
        guard !keysWatched, diagLog != nil else { return }
        keysWatched = true
        _ = NSEvent.addLocalMonitorForEvents(matching: .keyDown) { event in
            let window = event.window ?? NSApp.keyWindow
            note(
                "KEY \(event.keyCode) mods=\(event.modifierFlags.rawValue & 0x1F0000) before=\(name(window?.firstResponder)) cell=\(cellHolding(window?.firstResponder))"
            )
            DispatchQueue.main.async {
                MainActor.assumeIsolated {
                    note(
                        "  after=\(name(window?.firstResponder)) cell=\(cellHolding(window?.firstResponder))"
                    )
                    if event.keyCode == 48 {
                        note("  walk: \(walk(from: window?.firstResponder as? NSView))")
                    }
                }
            }
            return event
        }
    }

    static func cellHolding(_ responder: NSResponder?) -> String {
        var view = responder as? NSView
        while let current = view {
            if let cell = current as? TalkCell {
                return
                    "\(name(cell)) accepts=\(cell.acceptsFirstResponder) canKey=\(cell.canBecomeKeyView)"
            }
            view = current.superview
        }
        return "none"
    }

    override func performKeyEquivalent(with event: NSEvent) -> Bool {
        let took = super.performKeyEquivalent(with: event)
        if event.modifierFlags.contains(.command) {
            Self.note("performKeyEquivalent \(event.keyCode) in \(Self.name(self)) took=\(took)")
        }
        return took
    }

    override func isAccessibilityElement() -> Bool {
        false
    }

    // Throwaway: what Tab does in a row's hosting view.
    static let diagKeys = ProcessInfo.processInfo.environment["DIAG_KEYS"] ?? ""
    nonisolated static let diagLog = ProcessInfo.processInfo.environment["DIAG_KEYS_LOG"]

    nonisolated static func note(_ line: String) {
        guard let diagLog else { return }
        let url = URL(fileURLWithPath: diagLog)
        let data = Data((line + "\n").utf8)
        if let handle = try? FileHandle(forWritingTo: url) {
            handle.seekToEndOfFile()
            handle.write(data)
            try? handle.close()
        } else {
            try? data.write(to: url)
        }
    }

    nonisolated(unsafe) static var counts: [String: Int] = [:]
    nonisolated(unsafe) static var since = Date()

    nonisolated(unsafe) static var lastBeat = Date()
    nonisolated(unsafe) static var beating = false

    /// Throwaway: a beat on the main thread four times a second, and a
    /// watch on another thread that notes when the beats stop.
    static func startBeats(table: NSTableView) {
        guard diagLog != nil, !beating else { return }
        beating = true
        var ticks = 0
        let timer = Timer(timeInterval: 0.25, repeats: true) { [weak table] _ in
            MainActor.assumeIsolated {
                let gap = Date().timeIntervalSince(lastBeat)
                lastBeat = Date()
                ticks += 1
                if gap > 0.6 { note("beat gap \(String(format: "%.2f", gap)) s") }
                if ticks % 8 == 0, let table {
                    let top = table.enclosingScrollView?.contentView.bounds.minY ?? -1
                    note("beat top=\(top) height=\(table.frame.height) rows=\(table.numberOfRows)")
                }
            }
        }
        RunLoop.main.add(timer, forMode: .common)
        Thread.detachNewThread {
            var told = 0
            while true {
                Thread.sleep(forTimeInterval: 1)
                let stalled = Int(Date().timeIntervalSince(lastBeat))
                if stalled >= 2, stalled != told {
                    told = stalled
                    note("main stalled for \(stalled) s")
                }
            }
        }
    }

    static func count(_ what: String) {
        counts[what, default: 0] += 1
        guard Date().timeIntervalSince(since) >= 1 else { return }
        let line = counts.sorted { $0.key < $1.key }.map { "\($0.key)=\($0.value)" }.joined(
            separator: " ")
        note("counts in \(String(format: "%.2f", Date().timeIntervalSince(since))) s: \(line)")
        counts = [:]
        samples = 0
        since = Date()
    }

    nonisolated(unsafe) static var samples = 0

    static func sample(_ line: String) {
        guard samples < 12 else { return }
        samples += 1
        note("  " + line)
    }

    static func walk(from start: NSView?) -> String {
        var view = start
        var seen: [String] = []
        for _ in 0..<160 {
            guard let current = view else { seen.append("nil"); break }
            seen.append("\(name(current))[\(current.canBecomeKeyView ? "key" : "-")]")
            view = current.nextKeyView
            if view === start { seen.append("back to start"); break }
        }
        return seen.joined(separator: " > ")
    }

    static func name(_ view: Any?) -> String {
        guard let view = view as? NSObject else { return "nil" }
        let address = String(UInt(bitPattern: ObjectIdentifier(view).hashValue), radix: 16)
        return "\(type(of: view))@\(address)"
    }

    private var table: NSTableView? {
        var view = superview
        while let current = view, !(current is NSTableView) { view = current.superview }
        return view as? NSTableView
    }

    private func visibleCells() -> [TalkCell] {
        guard let table else { return [] }
        let range = Range(table.rows(in: table.visibleRect)) ?? 0..<0
        return range.compactMap {
            table.view(atColumn: 0, row: $0, makeIfNecessary: false) as? TalkCell
        }
    }

    private func chain() -> String {
        var line = "self=\(Self.name(self)) next=\(Self.name(super.nextKeyView))"
        line += " nextValid=\(Self.name(super.nextValidKeyView)) prev=\(Self.name(previousKeyView))"
        line += " canBecomeKey=\(canBecomeKeyView) accepts=\(acceptsFirstResponder)"
        if let table {
            line +=
                " table.next=\(Self.name(table.nextKeyView)) table.nextValid=\(Self.name(table.nextValidKeyView))"
            line += " scroll.next=\(Self.name(table.enclosingScrollView?.nextKeyView))"
            line += " scroll.prev=\(Self.name(table.enclosingScrollView?.previousKeyView))"
            line += " scroll.super=\(Self.name(table.enclosingScrollView?.superview))"
            line +=
                " scroll.super.next=\(Self.name(table.enclosingScrollView?.superview?.nextKeyView))"
        }
        line +=
            " first=\(Self.name(window?.firstResponder)) auto=\(window?.autorecalculatesKeyViewLoop ?? false)"
        return line
    }

    override func becomeFirstResponder() -> Bool {
        let took = super.becomeFirstResponder()
        Self.note("become took=\(took) \(chain())")
        return took
    }

    override func resignFirstResponder() -> Bool {
        let gave = super.resignFirstResponder()
        Self.note("resign gave=\(gave) self=\(Self.name(self))")
        return gave
    }

    override func keyDown(with event: NSEvent) {
        Self.note("keyDown \(event.keyCode) before first=\(Self.name(window?.firstResponder))")
        super.keyDown(with: event)
        Self.note("keyDown after first=\(Self.name(window?.firstResponder))")
        Self.note("walk: \(Self.walk(from: window?.firstResponder as? NSView))")
        if let table {
            let range = Range(table.rows(in: table.visibleRect)) ?? 0..<0
            let cells = range.compactMap {
                table.view(atColumn: 0, row: $0, makeIfNecessary: false) as? TalkCell
            }
            Self.note(
                "cells: "
                    + cells.map {
                        "\(Self.name($0)) accepts=\($0.acceptsFirstResponder) canKey=\($0.canBecomeKeyView)"
                    }.joined(separator: ", "))
        }
    }

    override func insertTab(_ sender: Any?) {
        Self.note("insertTab \(chain())")
        super.insertTab(sender)
    }

    override var nextValidKeyView: NSView? {
        let plain = super.nextValidKeyView
        Self.note("nextValidKeyView asked, plain \(Self.name(plain))")
        return plain
    }

    override var previousValidKeyView: NSView? {
        let plain = super.previousValidKeyView
        Self.note("previousValidKeyView asked, plain \(Self.name(plain))")
        return plain
    }

    // Tab. SwiftUI gives a row's buttons no place of their own in AppKit's
    // round of Tab, and says a row's hosting view takes no keyboard, so Tab
    // went past them. It moves among them only once the hosting view has
    // the keyboard. So a row whose own round holds a view that takes the
    // keyboard takes it too, from Tab and Shift-Tab, and SwiftUI then moves
    // among the row's buttons. A click leaves the keyboard where it was.

    override var canBecomeKeyView: Bool {
        super.canBecomeKeyView || holdsAKeyView
    }

    override var acceptsFirstResponder: Bool {
        super.acceptsFirstResponder || (holdsAKeyView && NSApp.currentEvent?.type == .keyDown)
    }

    /// Whether the row's own round of Tab holds a view that takes the
    /// keyboard. The round is followed by hand, and only while it stays in
    /// the row: AppKit's own search for the next view that takes the
    /// keyboard would ask each row below whether it does, and each of
    /// those would search again, which hung the chat page's tests.
    private var holdsAKeyView: Bool {
        var view = super.nextKeyView
        for _ in 0..<Self.mostViewsInARound {
            guard let current = view, current !== self, current.isDescendant(of: self) else {
                return false
            }
            if current.canBecomeKeyView { return true }
            view = current.nextKeyView
        }
        return false
    }

    /// How far the row follows its own round, in case it never leaves the
    /// row.
    private static let mostViewsInARound = 200
}

/// The frame of one row, which leads Tab and Shift-Tab on to the rows
/// beside it through the table.
final class TalkRowView: NSTableRowView {
    static let kind = NSUserInterfaceItemIdentifier("talk row")

    /// The last of the row's own views that Tab comes to. AppKit leads it
    /// back to the row's frame, so the frame's view before is that one.
    var lastOfItsOwn: NSView? {
        super.previousKeyView
    }

    override var nextKeyView: NSView? {
        get { (superview as? TalkTableView)?.keyView(after: self) ?? super.nextKeyView }
        set { super.nextKeyView = newValue }
    }

    override var previousKeyView: NSView? {
        (superview as? TalkTableView)?.keyView(before: self) ?? super.previousKeyView
    }
}

/// The table, which tells accessibility of the rows on screen alone. An
/// AppKit table tells it of every row, and makes each row's view to do so,
/// which for thousands of rows held the app still. It takes no keyboard
/// itself, so the app's keys reach the window, but Tab goes through the
/// buttons of the rows on screen, from the top.
///
/// AppKit leaves a table's rows out of the window's round of Tab: each
/// row's views lead round to the row's frame and back, so Tab that came
/// to a row with a button in it never left it. Here the table leads Tab
/// into its first row on screen, each row on to the next, and the last
/// out to what follows the table; Shift-Tab goes the same way back.
final class TalkTableView: NSTableView {
    override func accessibilityRole() -> NSAccessibility.Role? {
        .group
    }

    override var acceptsFirstResponder: Bool {
        false
    }

    override func accessibilityChildren() -> [Any]? {
        let range = Range(rows(in: visibleRect)) ?? 0..<0
        return range.compactMap { view(atColumn: 0, row: $0, makeIfNecessary: false) }
            .flatMap { $0.accessibilityChildren() ?? [] }
    }

    override func accessibilityRows() -> [any NSAccessibilityRow]? {
        nil
    }

    // A table's column tells accessibility of a cell for every row, and
    // makes the row's view when asked what the cell says: a UI test's look
    // at the window made rows all over a long talk this way and held the
    // app still for seconds at a time.

    override func accessibilityColumns() -> [Any]? {
        nil
    }

    override func accessibilityVisibleColumns() -> [Any]? {
        nil
    }

    override var nextKeyView: NSView? {
        get { rowsOnScreen.first?.view(atColumn: 0) as? NSView ?? super.nextKeyView }
        set { super.nextKeyView = newValue }
    }

    override var previousKeyView: NSView? {
        rowsOnScreen.last.map { $0.lastOfItsOwn ?? $0 } ?? super.previousKeyView
    }

    /// Where Tab goes after the row: into the next row on screen, or out of
    /// the table after the last. Nil for a row off screen, which keeps its
    /// own round.
    func keyView(after row: TalkRowView) -> NSView? {
        let rows = rowsOnScreen
        guard let at = rows.firstIndex(where: { $0 === row }) else { return nil }
        return rows.indices.contains(at + 1)
            ? rows[at + 1].view(atColumn: 0) as? NSView : super.nextKeyView
    }

    /// Where Shift-Tab goes before the row: to the last of the row above
    /// on screen, or out of the table before the first.
    func keyView(before row: TalkRowView) -> NSView? {
        let rows = rowsOnScreen
        guard let at = rows.firstIndex(where: { $0 === row }) else { return nil }
        return rows.indices.contains(at - 1)
            ? rows[at - 1].lastOfItsOwn ?? rows[at - 1] : super.previousKeyView
    }

    /// The frames of the rows with any part on screen, top first.
    private var rowsOnScreen: [TalkRowView] {
        let range = Range(rows(in: visibleRect)) ?? 0..<0
        return range.compactMap { rowView(atRow: $0, makeIfNecessary: false) as? TalkRowView }
    }
}

/// Throwaway: the table with no responsive scrolling.
final class TalkTableViewNotResponsive: NSTableView {
    override class var isCompatibleWithResponsiveScrolling: Bool { false }
}

/// Throwaway: a line in the key log from outside the design module.
public enum DiagLog {
    /// Writes the line to the key log, if there is one.
    @MainActor public static func note(_ line: String) {
        TalkCell.note(line)
    }
}
