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
    @ObservationIgnored private var arrangement: Board.Arrangement?
    /// The boxes you dragged that `shown` doesn't have in their new place yet.
    @ObservationIgnored private var moved: [String: Board.Spot] = [:]
    /// The version the next change is made on: the one shown, or a later one
    /// that differs from it only by what was dragged here.
    @ObservationIgnored private var known: Int
    /// Counts the drawings begun. A slow one may end after a newer one.
    @ObservationIgnored private var begun = 0
    /// The save before, which the next one waits for.
    @ObservationIgnored private var saving: Task<Void, Never>?
    /// The saves that have not ended. Until then what is read may be from
    /// before them.
    @ObservationIgnored private var saves = 0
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
        known = shown.version
    }

    /// The page shows this version from now on.
    public func shows(_ shown: ShownArtifact) async {
        self.shown = shown
        if saves == 0, shown.version >= known { moved = [:] }
        known = max(known, shown.version)
        await draw()
    }

    /// Does what the page's script says you did.
    public func hear(_ text: String) async {
        switch BoardSaid(text) {
        case .calledOff: drawings += 1
        case .moved(let id, let x, let y):
            guard let arrangement,
                let part = shown.parts.first(where: { $0.id == id && $0.kind == "box" })
            else { return }
            await move(part, to: Board.Spot(x: x, y: y, arrangement: arrangement))
        case nil: break
        }
    }

    private func draw() async {
        begun += 1
        let number = begun
        let drawing = await BoardDrawing.drawn(
            Board(shown).with(moved), style: BoardStyle(shown.look), canMove: acts != nil)
        guard number == begun else { return }
        arrangement = drawing.layout.arrangement
        text = drawing.page
        firstText = firstText ?? text
        drawings += 1
    }

    private func move(_ part: ArtifactPart, to spot: Board.Spot) async {
        moved[part.id] = spot
        notSaved = nil
        let before = saving
        saves += 1
        let now = Task {
            await before?.value
            await save(part, spot)
            saves -= 1
        }
        saving = now
        await draw()
        await now.value
        await readAgain()
    }

    /// Saves one box in its place, after the ones dragged before it.
    private func save(_ part: ArtifactPart, _ spot: Board.Spot) async {
        guard let acts, let settings = spot.settings else { return }
        let control = acts.control(for: Calls.artifactChange)
        await control.press(
            ArtifactChangeParams(
                artifact: shown.artifact.id, version: known,
                changes: [
                    ArtifactChangeAsked(kind: .arrange, part: part.id, settings: settings)
                ]))
        if case .done = control.state, let version = control.result?.version {
            // A version in between holds what somebody else did, which is not
            // on the page. The next change must still be compared with it.
            if version == known + 1 { known = version }
            return
        }
        notSaved = ArtifactWords.boxNotSaved(control.state)
        // It may have been dragged again meanwhile, and that is still to save.
        if moved[part.id] == spot { moved[part.id] = nil }
        await draw()
    }
}
