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
public struct TalkTable: NSViewRepresentable {
    let rows: [TalkRow]
    let shown: (Set<String>) -> Void

    /// The table of `rows`, oldest first.
    public init(rows: [TalkRow], shown: @escaping (Set<String>) -> Void = { _ in }) {
        self.rows = rows
        self.shown = shown
    }

    /// What keeps the rows and their heights.
    public func makeCoordinator() -> TalkTableRows {
        TalkTableRows()
    }

    /// The table of one column, with no header, in its scroll view.
    public func makeNSView(context: Context) -> NSScrollView {
        let table = TalkTableView()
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
        context.coordinator.watch(table, in: scroll)
        return scroll
    }

    /// Hands the table the rows as they are now.
    public func updateNSView(_ scroll: NSScrollView, context: Context) {
        context.coordinator.shown = shown
        // A view in a hosting view of its own does not see the page's
        // settings, such as its ground or its text size, so each row is
        // handed them.
        let settings = context.environment
        context.coordinator.update(
            rows: rows.map { TalkRow(id: $0.id, view: $0.view.environment(\.self, settings)) })
    }
}

/// The table's rows, their heights, and the rows on screen.
@MainActor public final class TalkTableRows: NSObject, NSTableViewDataSource, NSTableViewDelegate {
    var shown: (Set<String>) -> Void = { _ in }
    private weak var table: NSTableView?
    private var rows: [TalkRow] = []
    /// Where each row is, by its id.
    private var places: [String: Int] = [:]
    /// Each row's height as its view last gave it. A row is measured only
    /// once it is made, so only rows near the window ever are.
    private var heights: [String: CGFloat] = [:]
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
    /// How tall a row stands until its view is measured.
    private let guess: CGFloat = 80

    /// Starts on `table`, and hears each move of the window over it and
    /// each change of its size.
    func watch(_ table: NSTableView, in scroll: NSScrollView) {
        self.table = table
        let clip = scroll.contentView
        clip.postsBoundsChangedNotifications = true
        clip.postsFrameChangedNotifications = true
        let center = NotificationCenter.default
        center.addObserver(
            self, selector: #selector(windowMoved), name: NSView.boundsDidChangeNotification,
            object: clip)
        center.addObserver(
            self, selector: #selector(sizeChanged), name: NSView.frameDidChangeNotification,
            object: clip)
    }

    /// Takes the rows as they are now. Only what changed is drawn again: a
    /// reload of every row at each change of the talk would cost a long
    /// talk its frames.
    func update(rows new: [TalkRow]) {
        guard let table else { return }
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
        // The rows on screen are told at each update, though they may be the
        // same rows: the caller's own facts about them may have changed.
        rowsOnScreen = idsOnScreen(in: table)
        shown(rowsOnScreen)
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
        let cell = cells[id] ?? TalkCell()
        cells[id] = cell
        cell.rootView = measured(rows[row])
        used(id)
        return cell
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

    /// The row's view, which gives its height whenever it changes.
    private func measured(_ row: TalkRow) -> AnyView {
        AnyView(
            row.view
                .fixedSize(horizontal: false, vertical: true)
                .onGeometryChange(for: CGFloat.self) {
                    $0.size.height
                } action: { [weak self] in
                    self?.heightChanged(of: row.id, to: $0)
                }
                .frame(maxHeight: .infinity, alignment: .top))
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
        heights[id] = height
        Task { @MainActor [weak self] in self?.noteHeight(of: id, first: before == nil) }
    }

    /// Lays the rows out with the row's new height. A row the owner reads
    /// grows downward and moves only the rows under it, as a reply does
    /// while it comes in. A row wholly above the window, or one measured for
    /// the first time as it comes in at the window's top, would move the
    /// rows in the window instead, so the window moves with them.
    private func noteHeight(of id: String, first: Bool) {
        guard let table, let at = places[id] else { return }
        let was = table.rect(ofRow: at)
        let window = table.visibleRect
        withoutAnimation {
            table.noteHeightOfRows(withIndexesChanged: IndexSet(integer: at))
        }
        guard was.minY < window.minY, first || was.maxY <= window.minY else { return }
        scroll(table, to: window.minY + table.rect(ofRow: at).height - was.height)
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
        clip.scroll(to: NSPoint(x: clip.bounds.minX, y: top))
        scroll.reflectScrolledClipView(clip)
    }

    @objc private func windowMoved() {
        tellRowsOnScreen()
    }

    /// The window changed size, as it does once it is first laid out: it
    /// shows more rows or fewer.
    @objc private func sizeChanged() {
        tellRowsOnScreen()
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
    }

    override func isAccessibilityElement() -> Bool {
        false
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
