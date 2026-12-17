// Which notices are on screen, told to the app's one tracker each time they
// change, so that each notice gives its receipt once the owner has seen it.
// The tracker decides when a row counts as seen; the page only says what is
// on screen.

import Core
import LinkRecords
import SwiftUI

extension View {
    /// Keeps `onScreen` holding this notice's row while any of it is on
    /// screen, when the service saved it with an outbox row.
    func onScreenWhenSent(_ row: SavedNoticeRow, in onScreen: Binding<[ItemId: SavedNoticeRow]>)
        -> some View
    {
        modifier(NoticeOnScreen(row: row, onScreen: onScreen))
    }

    /// Tells the tracker of the notices on screen each time they change, and
    /// that none are once the page goes. `page` is the page's own key, so
    /// the page that comes next keeps its rows whichever is told first.
    func tellingNoticesOnScreen(
        _ onScreen: [ItemId: SavedNoticeRow], page: AnyHashable, context: ScreenContext
    ) -> some View {
        self
            .onChange(of: onScreen, initial: true) { _, rows in
                context.seen?.rowsOnScreen(
                    noticesOnScreen(Array(rows.values), from: context.source), drawnBy: page)
            }
            .onDisappear { context.seen?.rowsOnScreen([], drawnBy: page) }
    }
}

/// A notice's row, watched while it is on screen.
private struct NoticeOnScreen: ViewModifier {
    let row: SavedNoticeRow
    @Binding var onScreen: [ItemId: SavedNoticeRow]

    /// Any of the row counts, as the rule for a receipt says: the row is on
    /// screen.
    private static let anyOfIt = 0.01

    func body(content: Content) -> some View {
        if row.outId != nil {
            content.onScrollVisibilityChange(threshold: Self.anyOfIt) { shown in
                onScreen[row.id] = shown ? row : nil
            }
        } else {
            content
        }
    }
}
