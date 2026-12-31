// A whiteboard while its page is open: its drawing, and what you drag and type
// on the page, taken to the service.

import Foundation
import LinkRecords
import Observation

/// A whiteboard while its page is open.
@MainActor @Observable public final class BoardOnPage {
    /// The page as it is loaded, once the board is drawn. Later drawings go
    /// into the page that is there, so it stays where it was scrolled to.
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
    /// The boxes you dragged that `shown` doesn't have in their new place yet.
    @ObservationIgnored private var moved: [String: Board.Spot] = [:]
    /// The words you typed that `shown` doesn't have yet, by their parts.
    @ObservationIgnored private var typed: [String: TypedWords] = [:]
    /// What you are typing now, for a page that closes before you are done.
    @ObservationIgnored private var draft: TypedWords?
    /// What is still to be saved, in the order you did it. A box dragged
    /// again before its turn is saved once, where it is then.
    @ObservationIgnored private var unsaved: [ByHand] = []
    @ObservationIgnored private var saver: Task<Void, Never>?
    /// The version in which each part was saved from here. It is newer than
    /// the one shown until the whiteboard is read again.
    @ObservationIgnored private var savedIn: [String: Int] = [:]
    /// Draws one drawing after the other. Of those asked for meanwhile only
    /// the newest is drawn, so a very full board doesn't fall behind.
    @ObservationIgnored private var drawer: Task<Void, Never>?
    @ObservationIgnored private var isToDraw = false
    @ObservationIgnored private let acts: ActRunner?
    @ObservationIgnored private let readAgain: @MainActor () async -> ShownArtifact?

    /// One thing you did to a part.
    private enum ByHand: Equatable {
        case dragged(String)
        case typed(String)
    }

    /// A whiteboard of a source. A source that only reads has no `acts`, and
    /// its boxes stay as they are. `readAgain` reads the whiteboard again and
    /// gives it as it is now.
    public init(
        _ shown: ShownArtifact, acts: ActRunner?,
        readAgain: @escaping @MainActor () async -> ShownArtifact?
    ) {
        self.shown = shown
        self.acts = acts
        self.readAgain = readAgain
    }

    /// The page shows this version from now on.
    public func shows(_ shown: ShownArtifact) async {
        self.shown = shown
        // What is read may be from before the last save.
        if saver == nil, shown.version >= savedIn.values.max() ?? 0 {
            moved = [:]
            typed = [:]
            savedIn = [:]
        }
        await draw()
    }

    /// Does what the page's script says you did.
    public func hear(_ text: String) async {
        guard let said = BoardSaid(text) else { return }
        if case .draft(let words) = said { draft = words } else { await take(said) }
    }

    /// Saves what is still typed when the page closes. A field that is empty
    /// then is one you weren't done with, and it takes no box out.
    public func leaves() async {
        if let draft, !draft.text.isEmpty { await take(.typed(draft)) }
    }

    private func take(_ said: BoardSaid) async {
        draft = nil
        guard acts != nil, let done = taken(said) else {
            // The page waits for a drawing, which takes the box back.
            drawings += 1
            return
        }
        note = nil
        unsaved.removeAll { $0 == done }
        unsaved.append(done)
        let saving = saver ?? Task { await saveAll() }
        saver = saving
        await draw()
        await saving.value
    }

    /// Keeps what you did until it is saved. Nil when it changes nothing.
    private func taken(_ said: BoardSaid) -> ByHand? {
        switch said {
        case .moved(let part, let x, let y):
            guard let spot = spot(of: part, movedBy: BoardPoint(x: x, y: y)) else { return nil }
            moved[part] = spot
            return .dragged(part)
        case .typed(var words):
            let board = Board(shown)
            // A group is found by its name, so it always has one.
            guard let there = board.words(on: words.part), words.text != words.was,
                !words.text.isEmpty || !board.groups.contains(where: { $0.part == words.part })
            else { return nil }
            words.changedMeanwhile = words.was != typed[words.part]?.text ?? there
            typed[words.part] = words
            return .typed(words.part)
        case .draft, .calledOff: return nil
        }
    }

    /// The place of a box that was moved this far from where it stood. Nil
    /// when it wasn't moved, or no box can stand there.
    private func spot(of part: String, movedBy step: BoardPoint) -> Board.Spot? {
        guard let layout, let box = layout.boxes.first(where: { $0.box.part == part }) else {
            return nil
        }
        // A box that was just dragged may not be drawn in its new place yet.
        let before = moved[part].map { BoardPoint(x: $0.x, y: $0.y) } ?? box.rect.middle - box.own
        let place = before + step
        guard step.length > 0, abs(place.x) <= Board.Spot.furthest,
            abs(place.y) <= Board.Spot.furthest
        else { return nil }
        return Board.Spot(
            x: place.x, y: place.y, arrangement: layout.arrangement, boardWay: layout.board.way)
    }

    private func draw() async {
        isToDraw = true
        let drawing = drawer ?? Task { await drawAll() }
        drawer = drawing
        await drawing.value
    }

    private func drawAll() async {
        while isToDraw {
            isToDraw = false
            let drawing = await BoardDrawing.drawn(
                Board(shown).with(moved, words: typed.mapValues(\.text)),
                style: BoardStyle(shown.look), canMove: acts != nil)
            layout = drawing.layout
            text = drawing.page
            firstText = firstText ?? text
            drawings += 1
        }
        drawer = nil
    }

    private func saveAll() async {
        while !unsaved.isEmpty {
            switch unsaved.removeFirst() {
            case .dragged(let part): if let spot = moved[part] { await save(part, spot) }
            case .typed(let part): if let words = typed[part] { await save(words) }
            }
        }
        saver = nil
        _ = await readAgain()
    }

    private func save(_ part: String, _ spot: Board.Spot) async {
        guard let settings = spot.settings else { return }
        let asked = ArtifactChangeAsked(kind: .arrange, part: part, settings: settings)
        let state = await press(asked, on: part, in: version(of: part))
        if state == .done { return }
        note = ArtifactWords.boxNotSaved(state)
        // It may have been dragged again meanwhile, and that is still to save.
        if moved[part] == spot { moved[part] = nil }
        await draw()
    }

    /// Words you typed go over what somebody else wrote there meanwhile, which
    /// an earlier version still has. A box they changed isn't taken out unseen.
    private func save(_ words: TypedWords) async {
        let part = words.part
        guard let asked = words.asked(on: Board(shown)) else { return }
        let isTakenOut = asked.kind == .remove
        if isTakenOut, words.changedMeanwhile {
            return await takeBack(words, ArtifactWords.changedSoStays.text)
        }
        var state = await press(asked, on: part, in: version(of: part))
        var isOverOthers = words.changedMeanwhile
        if state.foundItChanged {
            if isTakenOut { return await takeBack(words, ArtifactWords.changedSoStays.text) }
            guard let now = await readAgain(), now.parts.contains(where: { $0.id == part }) else {
                return await takeBack(words, SlidesWords.gone.text)
            }
            isOverOthers = true
            state = await press(asked, on: part, in: now.version)
        }
        guard state == .done else {
            return await takeBack(words, ArtifactWords.whyNotSaved(state))
        }
        if isOverOthers { note = SlidesWords.bothChanged.text }
    }

    private func takeBack(_ words: TypedWords, _ why: String) async {
        note = ArtifactWords.wordsNotSaved(why, words.text)
        // They may have been typed anew meanwhile, and that is still to save.
        if typed[words.part] == words { typed[words.part] = nil }
        await draw()
    }

    /// The version to make a change on: the part is as it was in it.
    private func version(of part: String) -> Int { max(shown.version, savedIn[part] ?? 0) }

    private func press(_ asked: ArtifactChangeAsked, on part: String, in version: Int) async
        -> ActState
    {
        guard let acts else { return .ended(.notSent) }
        let control = acts.control(for: Calls.artifactChange)
        await control.press(
            ArtifactChangeParams(
                artifact: shown.artifact.id, version: version, changes: [asked]))
        if case .done = control.state, let version = control.result?.version {
            savedIn[part] = version
        }
        return control.state
    }
}
