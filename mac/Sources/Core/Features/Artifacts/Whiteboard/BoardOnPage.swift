// A whiteboard while its page is open: its drawing, and the boxes you drag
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
    /// Why the box dragged last went back to its place, if it did.
    public private(set) var notSaved: String?

    @ObservationIgnored private var shown: ShownArtifact
    /// Where everything stands in the newest drawing.
    @ObservationIgnored private var layout: BoardLayout?
    /// The boxes you dragged that `shown` doesn't have in their new place yet.
    @ObservationIgnored private var moved: [String: Board.Spot] = [:]
    /// The boxes still to be saved, in the order you dragged them. A box
    /// dragged again before its turn is saved once, where it is then.
    @ObservationIgnored private var unsaved: [String] = []
    @ObservationIgnored private var saver: Task<Void, Never>?
    /// The version in which each box was saved from here. It is newer than
    /// the one shown until the whiteboard is read again.
    @ObservationIgnored private var savedIn: [String: Int] = [:]
    /// Draws one drawing after the other. Of those asked for meanwhile only
    /// the newest is drawn, so a very full board doesn't fall behind.
    @ObservationIgnored private var drawer: Task<Void, Never>?
    @ObservationIgnored private var isToDraw = false
    @ObservationIgnored private let acts: ActRunner?
    @ObservationIgnored private let readAgain: @MainActor () async -> Void

    /// A whiteboard of a source. A source that only reads has no `acts`, and
    /// its boxes stay where they are. `readAgain` reads the whiteboard again.
    public init(
        _ shown: ShownArtifact, acts: ActRunner?, readAgain: @escaping @MainActor () async -> Void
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
            savedIn = [:]
        }
        await draw()
    }

    /// Does what the page's script says you did.
    public func hear(_ text: String) async {
        guard let said = BoardSaid(text) else { return }
        guard case .moved(let part, let x, let y) = said, acts != nil,
            let spot = spot(of: part, movedBy: BoardPoint(x: x, y: y))
        else {
            // The page waits for a drawing, which takes the box back.
            drawings += 1
            return
        }
        moved[part] = spot
        notSaved = nil
        unsaved.removeAll { $0 == part }
        unsaved.append(part)
        let saving = saver ?? Task { await saveAll() }
        saver = saving
        await draw()
        await saving.value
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
                Board(shown).with(moved), style: BoardStyle(shown.look), canMove: acts != nil)
            layout = drawing.layout
            text = drawing.page
            firstText = firstText ?? text
            drawings += 1
        }
        drawer = nil
    }

    private func saveAll() async {
        while !unsaved.isEmpty {
            let part = unsaved.removeFirst()
            if let spot = moved[part] { await save(part, spot) }
        }
        saver = nil
        await readAgain()
    }

    private func save(_ part: String, _ spot: Board.Spot) async {
        guard let acts, let settings = spot.settings else { return }
        let control = acts.control(for: Calls.artifactChange)
        await control.press(
            ArtifactChangeParams(
                artifact: shown.artifact.id, version: max(shown.version, savedIn[part] ?? 0),
                changes: [ArtifactChangeAsked(kind: .arrange, part: part, settings: settings)]))
        if case .done = control.state, let version = control.result?.version {
            savedIn[part] = version
            return
        }
        notSaved = ArtifactWords.boxNotSaved(control.state)
        // It may have been dragged again meanwhile, and that is still to save.
        if moved[part] == spot { moved[part] = nil }
        await draw()
    }
}
