// The card of a fact that waits for the owner's OK, on the memory page and on
// the dashboard. A press on its words opens where the fact came from in the
// card.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// A fact that waits for the owner's OK, with "No" and "Keep" as plain
/// presses.
struct MemoryHeldCardView: View {
    let card: MemoryHeldCard
    let page: MemoryPage
    let context: ScreenContext

    var body: some View {
        let control = page.decisions[card.id]
        let maySend = context.memoryMaySend(Calls.memoryDecide)
        let isOpen = page.open == card.id
        VStack(alignment: .leading, spacing: Space.blocks) {
            HStack(alignment: .center, spacing: Space.cards) {
                Button {
                    page.open = isOpen ? nil : card.id
                } label: {
                    VStack(alignment: .leading, spacing: 0) {
                        MarkedTextView(
                            inRow: card.text, role: .memoryLine,
                            outsideLabel: ShellWords.fromOutside)
                        Phrase(card.line, .note)
                    }
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .contentShape(Rectangle())
                }
                .buttonStyle(.press(.row))
                .accessibilityAddTraits(isOpen ? .isSelected : [])
                MemoryActLink(MemoryWords.no, maySend: maySend, state: control?.state) {
                    Task { await page.decide(card, keep: false) }
                }
                // Outside text may have been written to mislead, so the page
                // doesn't press the owner to keep what came after it.
                MemoryActButton(
                    MemoryWords.keep, kind: card.cameAfterOutside ? .line : .ink,
                    maySend: maySend, state: control?.state
                ) { Task { await page.decide(card, keep: true) } }
            }
            if isOpen { MemoryOpenFact(fact: card.id, page: page, context: context) }
            MemoryAfter(control: control, zone: context.zone)
        }
        .onWhiteSheet(padding: Space.inCard)
        .comesIntoView(if: page.openedAt == card.id)
    }
}
