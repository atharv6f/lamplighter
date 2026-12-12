// Which of the rows the service sent are on the chat's screen, told to the
// app's one tracker each time they change, so that each row gives its
// receipt once the owner has seen it. The tracker decides when a row counts
// as seen; the chat only says what is on screen.

import Core
import LinkRecords
import SwiftUI

extension View {
    /// Keeps `onScreen` holding this row's outbox row while any of the row
    /// is on screen, when the service sent it.
    func onScreenWhenSent(_ row: ChatRow, in onScreen: Binding<[String: OutId]>) -> some View {
        modifier(SentRowOnScreen(row: row, onScreen: onScreen))
    }

    /// Tells the tracker of the sent rows on screen each time they change,
    /// and that none are once the page goes. `page` is the page's own key,
    /// so the page that comes next keeps its rows whichever is told first.
    func tellingRowsOnScreen(
        _ onScreen: [String: OutId], page: AnyHashable, context: ScreenContext
    ) -> some View {
        self
            .onChange(of: onScreen, initial: true) { _, rows in
                tell(rows.values, page: page, context: context)
            }
            .onDisappear { tell([], page: page, context: context) }
    }
}

/// A row the service sent, watched while it is on screen.
private struct SentRowOnScreen: ViewModifier {
    let row: ChatRow
    @Binding var onScreen: [String: OutId]

    /// A reply taller than the window can never be half on screen, so any
    /// of the row counts, as the rule for a receipt says: the row is on
    /// screen.
    private static let anyOfIt = 0.01

    func body(content: Content) -> some View {
        if let outId = row.outId {
            content.onScrollVisibilityChange(threshold: Self.anyOfIt) { shown in
                onScreen[row.id] = shown ? outId : nil
            }
        } else {
            content
        }
    }
}

@MainActor private func tell(
    _ outIds: some Collection<OutId>, page: AnyHashable, context: ScreenContext
) {
    context.seen?.rowsOnScreen(
        outIds.map { DrawnRow(outId: $0, source: context.source, place: .mainWindow) },
        drawnBy: page)
}
