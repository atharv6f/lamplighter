// Throwaway: the talk drawn by AppKit's table, to time its scrolling against
// SwiftUI's stack. Each row is a SwiftUI view in a hosting view the table
// reuses; a row is measured only when it first comes into view, and other
// rows stand at a guessed height until then. Never merged.

import AppKit
import Design
import SwiftUI

/// The talk in AppKit's table.
struct ChatTable: NSViewRepresentable {
    /// One row of the table: its id and its view.
    struct Row {
        let id: String
        let view: AnyView
    }

    /// Whether the talk is drawn in the table: unless `--stack-talk` asks
    /// for the page's own stack.
    static let drawn = !CommandLine.arguments.contains("--stack-talk")

    let rows: [Row]
    /// Asks for the page before the first row, as the first row shows.
    let readOlder: (() -> Void)?
    @Environment(\.ground) private var ground

    func makeCoordinator() -> TableRows {
        TableRows()
    }

    func makeNSView(context: Context) -> NSScrollView {
        let table = NSTableView()
        let column = NSTableColumn(identifier: NSUserInterfaceItemIdentifier("talk"))
        column.resizingMask = .autoresizingMask
        table.addTableColumn(column)
        table.headerView = nil
        table.intercellSpacing = .zero
        table.backgroundColor = .clear
        table.selectionHighlightStyle = .none
        table.style = .plain
        table.columnAutoresizingStyle = .uniformColumnAutoresizingStyle
        table.dataSource = context.coordinator
        table.delegate = context.coordinator
        let scroll = NSScrollView()
        scroll.documentView = table
        scroll.hasVerticalScroller = true
        scroll.drawsBackground = false
        context.coordinator.table = table
        return scroll
    }

    func updateNSView(_ scroll: NSScrollView, context: Context) {
        context.coordinator.update(rows: rows, ground: ground, readOlder: readOlder)
    }
}

/// The table's rows, their measured heights, and the place kept in view.
@MainActor final class TableRows: NSObject, NSTableViewDataSource, NSTableViewDelegate {
    weak var table: NSTableView?
    private var rows: [ChatTable.Row] = []
    private var heights: [String: CGFloat] = [:]
    private var ground: Ground = .day
    private var readOlder: (() -> Void)?
    private var opened = false
    /// Older pages are asked for only once the table stands at its end.
    private var atTheEndOnce = false
    private let guess: CGFloat = 80
    private let sizer = NSHostingController(rootView: AnyView(EmptyView()))
    private let cellId = NSUserInterfaceItemIdentifier("row")

    func update(rows new: [ChatTable.Row], ground: Ground, readOlder: (() -> Void)?) {
        self.ground = ground
        self.readOlder = readOlder
        guard let table, let clip = table.enclosingScrollView?.contentView else { return }
        let kept = firstShown(in: table)
        let before = rows.map(\.id)
        let after = new.map(\.id)
        rows = new
        // Only rows that changed are drawn again: a reload of every row on
        // each change of the chat would be timed as the table's own cost.
        if after == before {
            redrawShown(in: table)
            return
        } else if after.count > before.count, Array(after.suffix(before.count)) == before {
            NSAnimationContext.runAnimationGroup { context in
                context.duration = 0
                table.insertRows(
                    at: IndexSet(integersIn: 0..<(after.count - before.count)), withAnimation: [])
            }
            redrawShown(in: table)
        } else {
            table.reloadData()
        }
        if !opened, !rows.isEmpty {
            opened = true
            toEnd(table)
            DispatchQueue.main.async {
                self.toEnd(table)
                self.atTheEndOnce = true
            }
            return
        }
        // The row that was at the top of the window stays there, as rows
        // come in above it.
        if let kept, let at = rows.firstIndex(where: { $0.id == kept.id }) {
            let top = table.rect(ofRow: at).minY + kept.offset
            clip.scroll(to: NSPoint(x: clip.bounds.minX, y: top))
            table.enclosingScrollView?.reflectScrolledClipView(clip)
        }
    }

    /// Hands the rows in the window their views again, as they are now.
    private func redrawShown(in table: NSTableView) {
        let shownRows = table.rows(in: table.visibleRect)
        for row in shownRows.lowerBound..<shownRows.upperBound where rows.indices.contains(row) {
            guard
                let cell = table.view(atColumn: 0, row: row, makeIfNecessary: false)
                    as? NSHostingView<AnyView>
            else { continue }
            cell.rootView = shown(rows[row].view)
        }
    }

    private func toEnd(_ table: NSTableView) {
        guard !rows.isEmpty else { return }
        table.scrollRowToVisible(rows.count - 1)
    }

    /// The first row in the window, and how far the window's top is below its top.
    private func firstShown(in table: NSTableView) -> (id: String, offset: CGFloat)? {
        let visible = table.visibleRect
        let at = table.row(at: NSPoint(x: visible.midX, y: visible.minY))
        guard rows.indices.contains(at) else { return nil }
        return (rows[at].id, visible.minY - table.rect(ofRow: at).minY)
    }

    func numberOfRows(in tableView: NSTableView) -> Int {
        rows.count
    }

    func tableView(_ tableView: NSTableView, heightOfRow row: Int) -> CGFloat {
        heights[rows[row].id] ?? guess
    }

    func tableView(_ tableView: NSTableView, shouldSelectRow row: Int) -> Bool {
        false
    }

    func tableView(_ tableView: NSTableView, viewFor tableColumn: NSTableColumn?, row: Int)
        -> NSView?
    {
        let view = shown(rows[row].view)
        let cell =
            (tableView.makeView(withIdentifier: cellId, owner: nil) as? NSHostingView<AnyView>)
            ?? {
                let made = NSHostingView(rootView: AnyView(EmptyView()))
                made.identifier = cellId
                return made
            }()
        cell.rootView = view
        measure(row, view, in: tableView)
        if row == 0, atTheEndOnce, let readOlder { DispatchQueue.main.async { readOlder() } }
        return cell
    }

    private func shown(_ view: AnyView) -> AnyView {
        AnyView(
            view
                .frame(maxWidth: PageWidth.reading.rawValue, alignment: .leading)
                .frame(maxWidth: .infinity)
                .padding(.top, Space.cards)
                .padding(.horizontal, Space.parts)
                .environment(\.ground, ground))
    }

    /// Measures a row the first time it shows, and keeps the rows in the
    /// window where they were when its height was a guess.
    private func measure(_ row: Int, _ view: AnyView, in table: NSTableView) {
        let id = rows[row].id
        guard heights[id] == nil else { return }
        sizer.rootView = view
        let width = table.tableColumns.first?.width ?? table.bounds.width
        let height = ceil(
            sizer.sizeThatFits(in: CGSize(width: width, height: .greatestFiniteMagnitude)).height)
        heights[id] = height
        let change = height - guess
        guard change != 0 else { return }
        DispatchQueue.main.async {
            guard let at = self.rows.firstIndex(where: { $0.id == id }),
                let clip = table.enclosingScrollView?.contentView
            else { return }
            let above = table.rect(ofRow: at).minY < table.visibleRect.minY
            NSAnimationContext.runAnimationGroup { context in
                context.duration = 0
                table.noteHeightOfRows(withIndexesChanged: IndexSet(integer: at))
            }
            if above {
                clip.scroll(to: NSPoint(x: clip.bounds.minX, y: clip.bounds.minY + change))
                table.enclosingScrollView?.reflectScrolledClipView(clip)
            }
        }
    }
}
