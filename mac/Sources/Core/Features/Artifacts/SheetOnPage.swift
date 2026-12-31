// A sheet while its page is open: what the owner does on the page, taken to
// the service, and what the page is told back.

import Foundation
import LinkRecords
import Words

/// A sheet while its page is open.
@MainActor public final class SheetOnPage: ArtifactOnPage {
    /// The name of the page's script.
    public static let scriptName = SheetScript.name
    /// The page's script.
    public static let script = SheetScript.source

    /// The version on the page.
    public private(set) var shown: ShownArtifact
    /// The version the next change is made on: the one shown, or a later one
    /// that differs from it only by what was typed here.
    private var known: Int

    private let loader: ReadLoader
    private let acts: ActRunner?
    /// Reads the sheet again.
    private let readAgain: @MainActor () async -> Void
    private let now: @MainActor () -> Date
    /// The change before, which the next one waits for.
    private var saving: Task<ToldPage?, Never>?

    /// A sheet of a source. A source that only reads has no `acts`.
    public init(
        _ shown: ShownArtifact, loader: ReadLoader, acts: ActRunner?,
        now: @escaping @MainActor () -> Date = { .now },
        readAgain: @escaping @MainActor () async -> Void
    ) {
        self.now = now
        self.shown = shown
        self.loader = loader
        self.acts = acts
        self.readAgain = readAgain
        known = shown.version
    }

    /// Whether the owner can type in a cell.
    public var canWrite: Bool { acts != nil }

    /// The whole page for a version.
    public func page(of shown: ShownArtifact) -> String {
        SheetPage.text(of: shown.tables, look: shown.look, canWrite: canWrite)
    }

    /// The page shows this version from now on.
    public func shows(_ shown: ShownArtifact) {
        self.shown = shown
        known = max(known, shown.version)
    }

    /// The style of its version's look.
    public var style: String? { SheetPage.style(shown.look) }

    /// Has the page say what its version says.
    public var filled: ToldPage {
        ToldPage(function: "fill", text: SheetPage.content(of: shown.tables, canWrite: canWrite))
    }

    /// Does what the page's script says the owner did. It gives what to tell
    /// the page, or nil when the page has no such thing.
    public func hear(_ text: String) async -> ToldPage? {
        switch SheetSaid(text, in: shown.tables) {
        case .pressed(let part): await behind(part)
        case .wrote(let row, let column, let typed):
            await write(
                part: spot(row, column),
                ArtifactChangeAsked(
                    kind: .write, part: row,
                    text: SheetScript.rowText(column: column, typed: typed)))
        case .added(let table, let column, let typed):
            await write(
                part: "\(table).\(columnId(column, in: table))",
                ArtifactChangeAsked(
                    kind: .add, text: SheetScript.newRowText(column: column, typed: typed),
                    after: table))
        case .deleted(let part):
            await write(part: part, ArtifactChangeAsked(kind: .remove, part: part))
        case .askedColors(let part): colors(for: part)
        case .coloredRow(let row, let color):
            await write(
                part: row,
                ArtifactChangeAsked(kind: .write, part: row, text: SheetScript.rowText(color)))
        case .coloredMark(let mark, let color):
            await write(
                part: mark,
                ArtifactChangeAsked(kind: .write, part: mark, text: SheetScript.markText(color)))
        case .coloredAlike(let row, let column, let color):
            await colorAlike(row, column, color)
        case nil: nil
        }
    }

    /// The card to choose a color from, for a row or a mark on the page.
    private func colors(for part: String) -> ToldPage? {
        if let mark = shown.tables.lazy.flatMap(\.marks).first(where: { $0.id == part }) {
            return ToldPage(function: "colors", text: SheetScript.colorsCard(mark))
        }
        guard let (row, table) = found(row: part) else { return nil }
        let alike = RowsAlike.choices(for: row, of: table, today: sheetDay(now()))
        return ToldPage(
            function: "colors", text: SheetScript.colorsCard(row, of: table, alike: alike))
    }

    private func colorAlike(_ row: String, _ column: String, _ color: SheetColor) async
        -> ToldPage?
    {
        guard let (found, table) = found(row: row),
            let alike = RowsAlike.choices(for: found, of: table, today: sheetDay(now()))
                .first(where: { $0.column == column })
        else { return nil }
        let mark = ArtifactChangeAsked(
            kind: .add, text: SheetScript.newMarkText(alike, color), after: table.id)
        // The row's own color would lie over the one just chosen.
        let bare = ArtifactChangeAsked(
            kind: .write, part: row, text: SheetScript.rowText(.asMarks))
        return await write(part: row, found.ownMark ? [bare, mark] : [mark])
    }

    private func found(row: String) -> (ShownTable.Row, ShownTable)? {
        shown.tables.lazy.compactMap { table in
            table.rows.first { $0.id == row }.map { ($0, table) }
        }.first
    }

    private func columnId(_ name: String, in table: String) -> String {
        let columns = shown.tables.first { $0.id == table }?.columns
        return columns?.first { $0.name == name }?.id ?? ""
    }

    /// A cell's name on the page.
    private func spot(_ row: String, _ column: String) -> String {
        let columns = shown.tables.first { $0.rows.contains { $0.id == row } }?.columns
        return "\(row).\(columns?.first { $0.name == column }?.id ?? "")"
    }

    /// Saves a cell, or a row added or deleted, after what was typed before it.
    private func write(part: String, _ change: ArtifactChangeAsked) async -> ToldPage? {
        await write(part: part, [change])
    }

    private func write(part: String, _ changes: [ArtifactChangeAsked]) async -> ToldPage? {
        let before = saving
        let now = Task {
            _ = await before?.value
            return await save(part: part, changes)
        }
        saving = now
        return await now.value
    }

    private func save(part: String, _ changes: [ArtifactChangeAsked]) async -> ToldPage? {
        guard let acts else { return nil }
        let control = acts.control(for: Calls.artifactChange)
        await control.press(
            ArtifactChangeParams(
                artifact: shown.artifact.id, version: known,
                changes: changes))
        guard case .done = control.state, let version = control.result?.version else {
            if control.state.screenReadsAgain { await readAgain() }
            return ToldPage(
                function: "refused", text: SheetScript.why(part, SheetWords.notSaved(control.state))
            )
        }
        // The cell said that already, written in another way.
        if version <= shown.version { return filled }
        // A version in between holds what somebody else did, which is not on
        // the page. The next change must still be compared with it.
        if version == known + 1 { known = version }
        await readAgain()
        return nil
    }

    /// Reads what is behind a number, at the version on the page: the owner
    /// pressed the number that stands there.
    private func behind(_ part: String) async -> ToldPage {
        let params = SheetBehindParams(
            artifact: shown.artifact.id, version: shown.version, part: part)
        let answer = await loader.readOnce(Calls.sheetBehind, params)
        guard case .answered(let found) = answer else {
            return ToldPage(
                function: "refused",
                text: SheetScript.why(part, SheetWords.couldNotWorkOut.text))
        }
        return ToldPage(function: "behind", text: SheetScript.card(part, found))
    }
}
