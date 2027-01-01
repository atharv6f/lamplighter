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

    /// How high the tools at the foot of the page stand.
    private static let footTools: CGFloat = 48

    let shown: ShownArtifact
    @State private var board: BoardOnPage
    @State private var page: WalledPage

    private let appears: (WalledPage) -> Void

    /// `beside` are other scripts of the app's own for the same page, and
    /// `appears` is told of the page, so that their functions can be called.
    init(
        shown: ShownArtifact, board: BoardOnPage, beside others: [PageScript] = [],
        appears: @escaping (WalledPage) -> Void = { _ in }
    ) {
        self.shown = shown
        self.appears = appears
        _board = State(initialValue: board)
        _page = State(
            initialValue: WalledPage(
                scripts: [
                    PageScript(name: BoardScript.name, source: BoardScript.source) {
                        [weak board] text in
                        Task { await board?.hear(text) }
                    }
                ] + others))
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
            if let note = board.note {
                // Above the tools at the foot of the page, on a ground of its own:
                // the board is behind it.
                RecordTextView(RecordText(note), role: .chatQuiet)
                    .padding(.vertical, Space.related)
                    .padding(.horizontal, Space.inCard)
                    .background(Palette.sheet, in: RoundedRectangle(cornerRadius: Radius.control))
                    .padding(.horizontal, Space.cards)
                    .padding(.bottom, Space.cards + Self.footTools)
            }
        }
        .onAppear { appears(page) }
        .onDisappear { Task { [board] in await board.leaves() } }
        .task(id: shown) { await board.shows(shown) }
        .task(id: Moment(drawings: board.drawings, isOpen: page.state == .open)) {
            guard let text = board.text else { return }
            // A page that isn't open yet is told once it is.
            _ = try? await page.call("draw", of: BoardScript.name, with: text)
        }
    }
}
