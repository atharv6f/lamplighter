// A whiteboard in the app: its page, and the boxes you drag on it.

import Core
import Design
import LinkRecords
import Observation
import SwiftUI
import Words

/// The whiteboard of one artifact while it is open.
@MainActor @Observable final class BoardShown {
    /// Saves new settings of a part that was read at a version. It gives the
    /// version that made, or nil when it couldn't be saved.
    typealias Save = @MainActor (_ part: String, _ settings: [String: Json], _ readAt: Int) async
        -> Int?

    /// The text the page is opened with, once the board is drawn. Every later
    /// drawing is put into the page that is open, so it doesn't blink and
    /// stays scrolled where it was.
    private(set) var firstText: String?
    /// Whether the box dragged last couldn't be saved, and went back.
    private(set) var couldNotSave = false

    @ObservationIgnored private(set) var page = WalledPage()
    @ObservationIgnored private let save: Save
    @ObservationIgnored private var shown: ShownArtifact?
    @ObservationIgnored private var drawing: BoardDrawing?
    /// Where you put boxes, until the artifact that comes in says it too. The
    /// version is nil while the box is being saved.
    @ObservationIgnored private var moved: [String: (spot: Board.Spot, version: Int?)] = [:]
    /// The version the last drag of each box made, which the next one is made on.
    @ObservationIgnored private var savedAt: [String: Int] = [:]
    @ObservationIgnored private var drawings = 0
    @ObservationIgnored private var lastSave: Task<Void, Never>?

    init(save: @escaping Save) {
        self.save = save
        page = WalledPage(scripts: [BoardScript.script { [weak self] in self?.hear($0) }])
    }

    /// Shows the board as it was read.
    func show(_ shown: ShownArtifact) async {
        self.shown = shown
        moved = moved.filter { $0.value.version.map { $0 > shown.version } ?? true }
        await draw()
    }

    private func draw() async {
        guard let shown else { return }
        drawings += 1
        let number = drawings
        let drawing = await BoardDrawing.drawn(
            Board(shown).with(moved.mapValues(\.spot)), style: BoardStyle(shown.look))
        // A newer drawing is on its way.
        guard number == drawings else { return }
        self.drawing = drawing
        if firstText == nil { firstText = drawing.page } else { await putInPage() }
    }

    /// A page that isn't open yet asks for the drawing when it is.
    private func putInPage() async {
        guard let drawing else { return }
        _ = try? await page.call("draw", of: BoardScript.name, with: drawing.page)
    }

    private func hear(_ text: String) {
        switch BoardSaid(text) {
        case .drawAgain: Task { await putInPage() }
        case .moved(let part, let x, let y): move(part, toX: x, y: y)
        case nil: break
        }
    }

    private func move(_ id: String, toX x: Double, y: Double) {
        guard let artifact = shown,
            let part = artifact.parts.first(where: { $0.id == id && $0.kind == "box" }),
            let arrangement = drawing?.layout.arrangement
        else { return }
        let spot = Board.Spot(x: x, y: y, arrangement: arrangement)
        moved[id] = (spot, nil)
        couldNotSave = false
        let earlier = lastSave
        lastSave = Task {
            await draw()
            // One at a time, so the second drag of a box is made on the first.
            await earlier?.value
            let readAt = max(savedAt[id] ?? 0, artifact.version)
            let version = await save(id, part.settings(at: spot), readAt)
            savedAt[id] = version ?? savedAt[id]
            // It was dragged again meanwhile.
            guard moved[id]?.spot == spot else { return }
            if let version {
                moved[id] = (spot, version)
            } else {
                moved[id] = nil
                couldNotSave = true
                await draw()
            }
        }
    }
}

/// A whiteboard beside its chat.
struct BoardView: View {
    let artifact: ShownArtifact
    let board: BoardShown

    var body: some View {
        Group {
            if let text = board.firstText {
                WalledPageView(html: text, page: board.page)
            } else {
                Color.clear
            }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .overlay(alignment: .bottom) {
            if board.couldNotSave {
                Phrase(ArtifactWords.boxNotSaved, .chatDetailText).padding(Space.cards)
            }
        }
        .task(id: artifact) { await board.show(artifact) }
    }
}
