// A whiteboard in the app: its page, with the app's own script in it.

import Core
import Design
import SwiftUI

/// A whiteboard in the app.
struct BoardView: View {
    /// What the page has to draw, and whether it can be told yet.
    private struct Moment: Equatable {
        let drawings: Int
        let isOpen: Bool
    }

    let shown: ShownArtifact
    @State private var board: BoardOnPage
    @State private var page: WalledPage

    init(shown: ShownArtifact, board: BoardOnPage) {
        self.shown = shown
        _board = State(initialValue: board)
        _page = State(
            initialValue: WalledPage(scripts: [
                PageScript(name: BoardScript.name, source: BoardScript.source) {
                    [weak board] text in
                    Task { await board?.hear(text) }
                }
            ]))
    }

    var body: some View {
        Group {
            if let text = board.firstText {
                WalledPageView(html: text, page: page)
            } else {
                Color.clear
            }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .overlay(alignment: .bottom) {
            if let why = board.notSaved {
                RecordTextView(RecordText(why), role: .chatQuiet)
                    .padding(Space.cards)
            }
        }
        .task(id: shown) { await board.shows(shown) }
        .task(id: Moment(drawings: board.drawings, isOpen: page.state == .open)) {
            guard let text = board.text else { return }
            // A page that isn't open yet is told once it is.
            _ = try? await page.call("draw", of: BoardScript.name, with: text)
        }
    }
}
