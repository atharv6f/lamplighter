// A whiteboard while its page is open: its drawing, and what you do on the
// page by hand, taken to the service.

import Foundation
import LinkRecords
import Observation

/// A whiteboard while its page is open.
@MainActor @Observable public final class BoardOnPage {
    /// The page as it is loaded, once the board is drawn. Later drawings go
    /// into the page that is there, so it stays where you look at it.
    public private(set) var firstText: String?
    /// The page as it should be now.
    public private(set) var text: String?
    /// Counts what the page is to draw. It counts on also when the drawing is
    /// the same, for a box that goes back to its place.
    public private(set) var drawings = 0
    /// What to say of the last change by hand, such as why it isn't saved.
    public private(set) var note: String?

    @ObservationIgnored private var shown: ShownArtifact
    /// Where everything stands in the newest drawing.
    @ObservationIgnored private var layout: BoardLayout?
    /// What you did that `shown` doesn't have yet, in that order.
    @ObservationIgnored private var deeds: [Done] = []
    /// The words you typed that `shown` doesn't have yet.
    @ObservationIgnored private var typed: [BoardRef: Typed] = [:]
    /// What you are doing now, for a page that closes before you are done.
    @ObservationIgnored private var draft: BoardSaid?
    /// What "Copy" holds.
    @ObservationIgnored private var clip: BoardClip?
    /// What is still to be saved, in the order you did it.
    @ObservationIgnored private var turns: [Turn] = []
    @ObservationIgnored private var saver: Task<Void, Never>?
    @ObservationIgnored private var steps: BoardSteps
    /// What the next drawing marks.
    @ObservationIgnored private var picked: [BoardRef] = []
    /// Draws one drawing after the other. Of those asked for meanwhile only
    /// the newest is drawn, so a very full board doesn't fall behind.
    @ObservationIgnored private var drawer: Task<Void, Never>?
    @ObservationIgnored private var isToDraw = false
    @ObservationIgnored private let acts: ActRunner?
    @ObservationIgnored private let newKey: () -> String
    @ObservationIgnored private let readAgain: @MainActor () async -> ShownArtifact?

    /// One thing you did, and the version it was saved in.
    private struct Done {
        let deed: BoardDeed
        let id: Int
        var savedIn: Int?
    }

    /// The words on one thing, and the version they were saved in.
    private struct Typed: Equatable {
        var words: TypedWords
        var savedIn: Int?
    }

    private enum Turn: Equatable {
        case deed(Int)
        case typed(BoardRef)
        case undo, redo
    }

    @ObservationIgnored private var lastDeed = 0

    /// A whiteboard of a source. A source that only reads has no `acts`, and
    /// its page has no tools. `readAgain` reads the whiteboard again and gives
    /// it as it is now. `newKey` gives the key of each new box.
    public init(
        _ shown: ShownArtifact, acts: ActRunner?,
        newKey: @escaping () -> String = BoardOnPage.randomKey,
        readAgain: @escaping @MainActor () async -> ShownArtifact?
    ) {
        self.shown = shown
        self.acts = acts
        self.newKey = newKey
        self.readAgain = readAgain
        steps = BoardSteps(shown.version)
    }

    /// A key no other box has. A chat may add boxes at the same time, so the
    /// next free number would not do.
    public nonisolated static func randomKey() -> String {
        "h" + UUID().uuidString.filter(\.isHexDigit).prefix(12).lowercased()
    }

    /// The page shows this version from now on.
    public func shows(_ shown: ShownArtifact) async {
        take(shown)
        // While something is being saved, its version is still to be told.
        if saver == nil { steps.came(self.shown.version) }
        await draw()
    }

    /// Does what the page's script says you did.
    public func hear(_ text: String) async {
        guard let said = BoardSaid(text) else { return }
        switch said {
        case .draft(let inner): draft = inner
        // Nothing on the board is other than it was, so the page waits for no drawing.
        case .held(let refs): clip = layout.map { now.held(refs, on: $0) }
        default: await take(said)
        }
    }

    /// Saves what is still typed when the page closes. A field that is empty
    /// then is one you weren't done with, and it takes no box out.
    public func leaves() async {
        guard let draft else { return }
        if case .typed(let words) = draft, words.text.isEmpty { return }
        await take(draft)
    }

    // What is on the board.

    /// The board as it is saved, with all you did since.
    private var now: Board {
        deeds.reduce(Board(shown)) { $0.with($1.deed) }.with(words: typed.mapValues(\.words.text))
    }

    /// Takes in a version that was read. One from before the last save would
    /// take back what you did.
    private func take(_ read: ShownArtifact) {
        guard read.version >= shown.version else { return }
        shown = read
        func isShown(_ version: Int?) -> Bool { version.map { $0 <= read.version } ?? false }
        deeds.removeAll { isShown($0.savedIn) }
        typed = typed.filter { !isShown($0.value.savedIn) }
    }

    private func take(_ said: BoardSaid) async {
        draft = nil
        guard acts != nil, let turn = turn(for: said) else {
            // The page waits for a drawing, which takes the box back.
            drawings += 1
            return
        }
        note = nil
        turns.append(turn)
        let saving = saver ?? Task { await saveAll() }
        saver = saving
        await draw()
        await saving.value
    }

    /// Keeps what you did until it is saved. Nil when it changes nothing.
    private func turn(for said: BoardSaid) -> Turn? {
        switch said {
        case .undid: return canUndo ? .undo : nil
        case .redid: return canRedo ? .redo : nil
        case .typed(let words): return turn(for: words)
        default:
            guard let deed = deed(for: said) else { return nil }
            lastDeed += 1
            deeds.append(Done(deed: deed, id: lastDeed))
            picked = deed.picked
            return .deed(lastDeed)
        }
    }

    private func deed(for said: BoardSaid) -> BoardDeed? {
        guard let layout else { return nil }
        guard said == .pasted else { return now.deed(for: said, on: layout, newKey: newKey) }
        guard var held = clip else { return nil }
        defer { clip = held }
        return now.pasted(&held, on: layout, newKey: newKey)
    }

    private func turn(for words: TypedWords) -> Turn? {
        var words = words
        // A group is found by its name, so it always has one.
        if case .group = words.ref, words.text.isEmpty { return nil }
        guard let there = now.words(on: words.ref), words.text != words.was else { return nil }
        words.changedMeanwhile = words.was != there
        typed[words.ref] = Typed(words: words)
        // Typed anew before its turn, it is saved once.
        turns.removeAll { $0 == .typed(words.ref) }
        return .typed(words.ref)
    }

    /// What isn't saved yet can be undone too: Undo waits for its turn.
    private var canUndo: Bool { steps.back != nil || saver != nil }
    /// What is being saved takes the place of what was undone.
    private var canRedo: Bool { steps.forward != nil && saver == nil }

    // Drawing.

    private func draw() async {
        isToDraw = true
        let drawing = drawer ?? Task { await drawAll() }
        drawer = drawing
        await drawing.value
    }

    private func drawAll() async {
        while isToDraw {
            isToDraw = false
            let tools = BoardTools(canUndo: canUndo, canRedo: canRedo, picked: picked)
            picked = []
            let drawing = await BoardDrawing.drawn(
                now, style: BoardStyle(shown.look), tools: acts == nil ? nil : tools)
            layout = drawing.layout
            text = drawing.page
            firstText = firstText ?? text
            drawings += 1
        }
        drawer = nil
    }

    // Saving, one thing after the other.

    /// Reads the whiteboard again after each, so that the next one names what
    /// is new by the part it is saved in.
    private func saveAll() async {
        while !turns.isEmpty {
            let turn = turns.removeFirst()
            switch turn {
            case .deed(let id): await saveDeed(id)
            case .typed(let ref): if let typed = typed[ref] { await save(typed.words) }
            case .undo: await go(to: steps.back) { $0.wentBack(as: $1) }
            case .redo: await go(to: steps.forward) { $0.wentForward(as: $1) }
            }
            await read()
            if !turns.isEmpty { await draw() }
        }
        saver = nil
        steps.came(shown.version)
        await draw()
    }

    @discardableResult private func read() async -> Bool {
        guard let read = await readAgain() else { return false }
        take(read)
        return true
    }

    private func saveDeed(_ id: Int) async {
        guard let deed = deeds.first(where: { $0.id == id })?.deed else { return }
        var state = await press(deed)
        // What somebody else changed meanwhile stays, and yours goes on top.
        if state?.foundItChanged == true, await read() { state = await press(deed) }
        if state == .done {
            guard let at = deeds.firstIndex(where: { $0.id == id }) else { return }
            deeds[at].savedIn = steps.newest
        } else {
            deeds.removeAll { $0.id == id }
            if let state { note = ArtifactWords.notDone(state) }
        }
    }

    /// Asks for all of a deed at once, of the board itself. Nil when nothing
    /// of it is left to ask for.
    private func press(_ deed: BoardDeed) async -> ActState? {
        guard let root = shown.parts.first(where: { $0.kind == "board" }),
            let settings = deed.asked(on: Board(shown))
        else { return nil }
        return await press(
            ArtifactChangeAsked(kind: .arrange, part: root.id, settings: settings))
    }

    /// Words you typed go over what somebody else wrote there meanwhile, which
    /// an earlier version still has. A box they changed isn't taken out unseen.
    private func save(_ words: TypedWords) async {
        guard let asked = words.asked(on: Board(shown)) else {
            return takeBack(words, SlidesWords.gone.text)
        }
        let isTakenOut = asked.kind == .remove
        if isTakenOut, words.changedMeanwhile {
            return takeBack(words, ArtifactWords.changedSoStays.text)
        }
        var state = await press(asked)
        var isOverOthers = words.changedMeanwhile
        if state.foundItChanged {
            if isTakenOut { return takeBack(words, ArtifactWords.changedSoStays.text) }
            guard await read(), words.asked(on: Board(shown)) != nil else {
                return takeBack(words, SlidesWords.gone.text)
            }
            isOverOthers = true
            state = await press(asked)
        }
        guard state == .done else { return takeBack(words, ArtifactWords.whyNotSaved(state)) }
        if typed[words.ref]?.words == words { typed[words.ref]?.savedIn = steps.newest }
        if isOverOthers { note = SlidesWords.bothChanged.text }
    }

    private func takeBack(_ words: TypedWords, _ why: String) {
        note = ArtifactWords.wordsNotSaved(why, words.text)
        // They may have been typed anew meanwhile, and that is still to save.
        if typed[words.ref]?.words == words { typed[words.ref] = nil }
    }

    private func press(_ asked: ArtifactChangeAsked) async -> ActState {
        guard let acts else { return .ended(.notSent) }
        let control = acts.control(for: Calls.artifactChange)
        await control.press(
            ArtifactChangeParams(
                artifact: shown.artifact.id, version: shown.version, changes: [asked]))
        if case .done = control.state, let version = control.result?.version {
            steps.saved(version)
        }
        return control.state
    }

    /// Puts an earlier version back, for Undo and Redo.
    private func go(to version: Int?, _ went: (inout BoardSteps, Int) -> Void) async {
        guard let version, let acts else { return }
        let control = acts.control(for: Calls.artifactGoBack)
        await control.press(
            ArtifactGoBackParams(
                artifact: shown.artifact.id, to: version, version: shown.version))
        if case .done = control.state, let now = control.result?.version {
            went(&steps, now)
        } else {
            note = ArtifactWords.whyNotSaved(control.state)
        }
    }
}
