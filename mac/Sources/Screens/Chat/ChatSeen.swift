// Which of the rows the service sent are on the chat's screen, told to the
// app's one tracker each time they change, so that each row gives its
// receipt once the owner has seen it. The tracker decides when a row counts
// as seen; the chat only says what is on screen.

import Core
import LinkRecords
import SwiftUI

/// The sent rows on one chat's screen. They are kept outside the view's
/// state on purpose: a row coming into sight must not draw the page again,
/// since drawing it again lays the lazily made rows out anew, which moves
/// them in and out of sight and calls here again without end.
@MainActor final class SentRowsOnScreen {
    private var rows: [String: OutId] = [:]
    private let context: ScreenContext

    /// The rows of one page, told under this object's own key, so the page
    /// that comes next keeps its rows whichever is told first.
    init(context: ScreenContext) {
        self.context = context
    }

    /// A row came into sight or left it. The tracker is told only of a
    /// change.
    func row(_ id: String, sent outId: OutId, shown: Bool) {
        let now = shown ? outId : nil
        guard rows[id] != now else { return }
        rows[id] = now
        tell(rows.values)
    }

    /// The page went: none of its rows are on screen.
    func pageGone() {
        rows = [:]
        tell([])
    }

    private func tell(_ outIds: some Collection<OutId>) {
        context.seen?.rowsOnScreen(
            outIds.map { DrawnRow(outId: $0, source: context.source, place: .mainWindow) },
            drawnBy: ObjectIdentifier(self))
    }
}

extension View {
    /// Tells `onScreen` while any of this row is on screen, when the service
    /// sent it.
    func onScreenWhenSent(_ row: ChatRow, in onScreen: SentRowsOnScreen) -> some View {
        modifier(SentRowWatched(row: row, onScreen: onScreen))
    }

    /// The same for a row drawn over the message box: nothing scrolls it out
    /// of sight, so it is on screen for as long as it is drawn.
    @ViewBuilder func onScreenOverTheBox(_ row: ChatRow, in onScreen: SentRowsOnScreen)
        -> some View
    {
        if let outId = row.outId {
            onAppear { onScreen.row(row.id, sent: outId, shown: true) }
                .onDisappear { onScreen.row(row.id, sent: outId, shown: false) }
        } else {
            self
        }
    }
}

/// A row the service sent, watched while it is on screen.
private struct SentRowWatched: ViewModifier {
    let row: ChatRow
    let onScreen: SentRowsOnScreen

    /// A reply taller than the window can never be half on screen, so any
    /// of the row counts, as the rule for a receipt says: the row is on
    /// screen.
    private static let anyOfIt = 0.01

    func body(content: Content) -> some View {
        if let outId = row.outId {
            content.onScrollVisibilityChange(threshold: Self.anyOfIt) { shown in
                onScreen.row(row.id, sent: outId, shown: shown)
            }
        } else {
            content
        }
    }
}
