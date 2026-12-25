// The card of a fact that waits for the owner's OK, on the memory page and on
// the dashboard.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// A fact that waits for the owner's OK, with "Keep" and "Discard" as plain
/// presses.
struct MemoryHeldCardView: View {
    let card: MemoryHeldCard
    let page: MemoryPage
    let context: ScreenContext

    var body: some View {
        let control = page.decisions[card.id]
        let maySend = context.memoryMaySend(Calls.memoryDecide)
        VStack(alignment: .leading, spacing: Space.blocks) {
            HStack(alignment: .center, spacing: Space.inCard) {
                VStack(alignment: .leading, spacing: Space.inControl) {
                    MarkedTextView(
                        card.text, role: .memoryAsked, outsideLabel: ShellWords.fromOutside)
                    Phrase(card.line, .note)
                    TextLink(MemoryWords.seeWhereItCameFrom) {
                        context.navigation.open(.memoryFact(card.id))
                    }
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                // Discard first: the fact came after outside text, which may
                // have been written to mislead.
                HStack(spacing: Space.related) {
                    MemoryActButton(
                        MemoryWords.discard, height: .small, maySend: maySend,
                        state: control?.state ?? .ready
                    ) { Task { await page.decide(card, keep: false) } }
                    MemoryActButton(
                        MemoryWords.keep, height: .small, maySend: maySend,
                        state: control?.state ?? .ready
                    ) { Task { await page.decide(card, keep: true) } }
                }
            }
            if let control,
                let after = actAfter(
                    control.state, canTryAgain: control.canTryAgain,
                    proofNotPossible: control.proofNotPossible)
            {
                ActAfterLines(after, drawing: [.tryAgain, .seeWhatWasSaved]) { offer in
                    switch offer {
                    case .tryAgain: Task { await control.tryAgain() }
                    case .seeWhatWasSaved: control.seeWhatWasSaved()
                    case .pressAgain, .openWorkingChat: break
                    }
                }
            }
        }
        .onWhiteSheet(padding: Space.cards)
    }
}
