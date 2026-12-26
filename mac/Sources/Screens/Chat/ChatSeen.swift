// Which of the rows the service sent are on the chat's screen, told to the
// app's one tracker each time they change, so that each row gives its
// receipt once the owner has seen it. The talk's table says which of its
// rows are on screen. The tracker decides when a row counts as seen; the
// chat only says what is on screen.

import Core
import LinkRecords
import SwiftUI

/// The sent rows on one chat's screen. They are kept outside the view's
/// state on purpose: a row coming into sight must not draw the page again
/// for nothing.
@MainActor final class SentRowsOnScreen {
    /// The talk's rows on screen, by row id.
    private var inTheTalk: [String: OutId] = [:]
    /// The rows drawn over the message box, which nothing scrolls away.
    private var overTheBox: [String: OutId] = [:]
    private let context: ScreenContext

    /// The rows of one page, told under this object's own key, so the page
    /// that comes next keeps its rows whichever is told first.
    init(context: ScreenContext) {
        self.context = context
    }

    /// The talk's sent rows now on screen, each with its row id. The
    /// tracker is told only of a change.
    func rowsInTheTalk(_ shown: [(String, OutId)]) {
        let now = Dictionary(shown) { first, _ in first }
        guard now != inTheTalk else { return }
        inTheTalk = now
        tellAll()
    }

    /// A row over the message box came into sight or left it.
    func rowOverTheBox(_ id: String, sent outId: OutId, shown: Bool) {
        let now = shown ? outId : nil
        guard overTheBox[id] != now else { return }
        overTheBox[id] = now
        tellAll()
    }

    /// The page went: none of its rows are on screen.
    func pageGone() {
        inTheTalk = [:]
        overTheBox = [:]
        tell([])
    }

    private func tellAll() {
        tell(Array(inTheTalk.values) + Array(overTheBox.values))
    }

    private func tell(_ outIds: [OutId]) {
        context.seen?.rowsOnScreen(
            outIds.map { DrawnRow(outId: $0, source: context.source, place: .mainWindow) },
            drawnBy: ObjectIdentifier(self))
    }
}

extension View {
    /// Tells `onScreen` while a row drawn over the message box is drawn,
    /// when the service sent it: nothing scrolls it out of sight.
    @ViewBuilder func onScreenOverTheBox(_ row: ChatRow, in onScreen: SentRowsOnScreen)
        -> some View
    {
        if let outId = row.outId {
            onAppear { onScreen.rowOverTheBox(row.id, sent: outId, shown: true) }
                .onDisappear { onScreen.rowOverTheBox(row.id, sent: outId, shown: false) }
        } else {
            self
        }
    }
}
