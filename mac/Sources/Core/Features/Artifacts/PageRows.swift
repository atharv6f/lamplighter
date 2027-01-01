// What an open page asks the app for: its rows, and to save one. The page's
// script is a model's, so it gets the rows of its own sheet and nothing else,
// and it saves only what the owner just did.

import Foundation
import LinkRecords
import Words

/// What a page's script asks of the app.
struct PageAsk: Decodable {
    /// What to do: `rows`, `add`, `write`, `remove`, `ask` or `act`.
    let what: String
    /// The table's name.
    let table: String?
    /// The row's id.
    let row: String?
    /// The cells, as the JSON text of an object.
    let cells: String?
    /// The words for the chat.
    let text: String?
    /// The app that something is to be done in.
    let place: SendPlace?
    /// What is to be done there, as the JSON text of an object.
    let form: String?
}

/// What the page's script gets back.
public enum PageAnswer: Sendable, Equatable {
    /// It worked. The text is JSON.
    case done(String)
    /// It didn't, and why.
    case refused(String)
}

/// Asks the owner about what a page proposes, and says whether it was done.
public typealias PageProposes = @MainActor (SendPlace, String) async -> PageAnswer

/// The rows of one page while it is open.
@MainActor public final class PageRows {
    /// How long after a press or a key a page may save. Long enough for one
    /// that asks for rows first, and short enough that a page nobody touches
    /// changes nothing.
    static let savesFor = Duration.seconds(10)
    /// The most asks that wait at once. A page can ask in a loop.
    static let mostWaiting = 50

    /// Runs after a row was saved, or couldn't be since it changed, and when
    /// the rows were changed elsewhere.
    public var changed: @MainActor () -> Void = {}
    /// Puts words in the message box of the chat beside the page.
    public var writes: (@MainActor (String) -> Void)?
    /// Asks the owner about what the page proposes to do in an account. Nil
    /// where nothing can be done.
    public var proposes: PageProposes?
    /// How many asks have no answer yet.
    public private(set) var waiting = 0
    /// Whether the page ever asked for its rows.
    public private(set) var wereAsked = false
    /// Whether the page tried to save before the owner ever touched it.
    public private(set) var savedByItself = false

    /// The sheet the rows are in.
    public let sheet: RowsSheet

    private let page: ArtifactId
    /// The tab the page is in. Nil in an artifact without tabs.
    private let tab: PartId?
    /// The version of the page, when it isn't the newest.
    private let version: Int?
    private let loader: ReadLoader
    private let acts: ActRunner?
    private let now: @MainActor () -> ContinuousClock.Instant
    private var pressedAt: ContinuousClock.Instant?
    /// Whether the last press of a button hasn't put words in the message box
    /// yet, or proposed something. One press does one of them once.
    private var mayWrite = false
    /// The sheet's version the next save is made on: the one the page read,
    /// or a later one that differs from it only by what was saved here.
    private var known: Int?
    /// The read on its way, which every ask meanwhile waits for.
    private var reading: Task<Result<String, Unanswered>, Never>?
    /// The save before, which the next one waits for.
    private var saving: Task<PageAnswer, Never>?

    /// The rows of a page, at a version or as it is now, which names `sheet`
    /// for them. A page with no `acts` only reads.
    public init(
        _ page: ArtifactId, tab: PartId? = nil, version: Int? = nil, in sheet: ArtifactId? = nil,
        loader: ReadLoader, acts: ActRunner?,
        now: @escaping @MainActor () -> ContinuousClock.Instant = { .now }
    ) {
        self.sheet = RowsSheet(sheet, loader: loader, acts: acts)
        self.page = page
        self.tab = tab
        self.version = version
        self.loader = loader
        self.acts = acts
        self.now = now
    }

    /// The owner pressed something on the page, or typed. Only the app's own
    /// script says so.
    public func pressed() {
        pressedAt = now()
    }

    /// The owner began to press something, as one presses a button. Typing and
    /// the end of a press don't count, or a page could ask at every letter.
    public func pressBegan() {
        pressed()
        mayWrite = true
    }

    /// Some artifact was changed, by a chat, a job or the owner. The page
    /// draws its rows again if it was the sheet they are in. What it asks for
    /// here never counts as read by the page, so a save meanwhile is still
    /// compared with the rows the page shows.
    public func artifactsChanged() async {
        _ = await saving?.value
        // The page's first rows may be on their way, from before the change.
        _ = await reading?.value
        // A page that got no rows waits for them.
        guard let shown = known ?? (sheet.trouble == nil ? nil : 0) else { return }
        let newest = await loader.readOnce(
            Calls.pageRows, PageRowsParams(page: page, tab: tab, pageVersion: version))
        if case .refused(let error) = newest { return sheet.wasRefused(error) }
        guard case .answered(let piece) = newest else { return }
        sheet.wasRead()
        guard piece.version > max(shown, known ?? 0) else {
            return
        }
        reading = nil
        changed()
    }

    /// Does what the page's script asks.
    public func answer(_ text: String) async -> PageAnswer {
        guard let ask = try? JSONDecoder().decode(PageAsk.self, from: Data(text.utf8)),
            waiting < Self.mostWaiting
        else { return .refused(MadePageWords.cannotAsk.text) }
        waiting += 1
        defer { waiting -= 1 }
        if ask.what == "rows" {
            wereAsked = true
            return await rows()
        }
        if ask.what == "ask" { return write(ask.text ?? "") }
        if ask.what == "act" { return await propose(ask) }
        guard let kind = Self.kinds[ask.what], let table = ask.table else {
            return .refused(MadePageWords.cannotAsk.text)
        }
        guard acts != nil, wasJustPressed else {
            if pressedAt == nil { savedByItself = true }
            return .refused(MadePageWords.savesAfterAPress.text)
        }
        let before = saving
        let task = Task {
            _ = await before?.value
            return await save(kind, table: table, row: ask.row, cells: ask.cells)
        }
        saving = task
        return await task.value
    }

    private var wasJustPressed: Bool {
        pressedAt.map { now() - $0 <= Self.savesFor } ?? false
    }

    /// Puts the page's words in the message box, for the owner to read and
    /// send. A page is a model's text, and may hold words from outside, so it
    /// never sends anything as the owner.
    private func write(_ text: String) -> PageAnswer {
        let words = SeenWords.shown(text)
        guard let writes, !words.isEmpty else {
            return .refused(MadePageWords.cannotAsk.text)
        }
        guard wasJustPressed, mayWrite else {
            return .refused(MadePageWords.asksAfterAPress.text)
        }
        mayWrite = false
        writes(words)
        return .done("null")
    }

    /// The apps a page can propose something in.
    private static let places: Set<SendPlace> = [.gmail, .calendar, .notion, .slack]

    /// Puts what the page proposes to the owner, whose question stands outside
    /// the page. The page hears only whether it was done.
    private func propose(_ ask: PageAsk) async -> PageAnswer {
        guard let proposes, let place = ask.place, Self.places.contains(place),
            let form = ask.form
        else { return .refused(MadePageWords.cannotAsk.text) }
        guard wasJustPressed, mayWrite else {
            return .refused(MadePageWords.asksAfterAPress.text)
        }
        mayWrite = false
        let answer = await proposes(place, form)
        // The owner's yes was a press too, so the page may save what came of it.
        if answer == .done("true") { pressed() }
        // A press on the page while it waited was about what stood there then.
        mayWrite = false
        return answer
    }

    private static let kinds: [String: PageSaveKind] = [
        "add": .add, "write": .write, "remove": .remove,
    ]

    private struct Unanswered: Error {
        let why: String
    }

    private func rows() async -> PageAnswer {
        switch await tables() {
        case .success(let text): .done(text)
        case .failure(let failure): .refused(failure.why)
        }
    }

    private func tables() async -> Result<String, Unanswered> {
        if let reading { return await reading.value }
        let task = Task { await read() }
        reading = task
        let found = await task.value
        // A save meanwhile lets go of this read, and the next ask starts anew.
        if reading == task { reading = nil }
        return found
    }

    /// Reads every piece at the first one's version, since the sheet may be
    /// changed meanwhile.
    private func read() async -> Result<String, Unanswered> {
        var text = ""
        var version: Int?
        var offset: Int?
        for _ in 0..<ArtifactPieces.most {
            let params = PageRowsParams(
                page: page, tab: tab, version: version, offset: offset,
                pageVersion: self.version)
            switch await loader.readOnce(Calls.pageRows, params) {
            case .answered(let piece):
                text += piece.tables
                version = piece.version
                offset = piece.nextOffset
            case .refused(let error):
                sheet.wasRefused(error)
                return .failure(Unanswered(why: error.message.text))
            default:
                sheet.wasRefused(nil)
                return .failure(Unanswered(why: MadePageWords.couldNotRead.text))
            }
            guard offset != nil else {
                known = max(known ?? 0, version ?? 0)
                sheet.wasRead()
                return .success(text)
            }
        }
        return .failure(Unanswered(why: MadePageWords.couldNotRead.text))
    }

    private func save(
        _ kind: PageSaveKind, table: String, row: String?, cells: String?
    ) async -> PageAnswer {
        // A page may add a row before it ever asked for one.
        if known == nil, case .failure(let failure) = await tables() {
            return .refused(failure.why)
        }
        guard let acts, let version = known else {
            return .refused(MadePageWords.couldNotRead.text)
        }
        let control = acts.control(for: Calls.pageSave)
        await control.press(
            PageSaveParams(
                page: page, tab: tab, version: version, kind: kind, table: table, row: row,
                cells: cells))
        reading = nil
        guard case .done = control.state, let saved = control.result else {
            if control.state.screenReadsAgain { changed() }
            return .refused(SheetWords.notSaved(control.state))
        }
        // A version in between holds what somebody else did, which the page
        // hasn't read. The next save must still be compared with it.
        if saved.version == version + 1 { known = saved.version }
        if saved.version > version { changed() }
        return .done(Self.json(saved.row))
    }

    private static func json(_ text: String) -> String {
        (try? JSONEncoder().encode(text)).map { String(decoding: $0, as: UTF8.self) } ?? "null"
    }
}
