// The card a count of the owner's own use draws in a chat: a bar for each of
// its biggest rows, each opening the chat or the job it is of, and the way to
// the Usage page.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// A count of the owner's own use, in the talk.
struct UseCardView: View {
    let card: UseCard
    let context: ScreenContext
    private let nameWidth: CGFloat = 180
    private let amountWidth: CGFloat = 84

    var body: some View {
        LinedCard {
            VStack(alignment: .leading, spacing: Space.related) {
                HStack(spacing: Space.blocks) {
                    Phrase(card.title, .useCardTitle)
                    Spacer(minLength: 0)
                    if let days = card.days { Phrase(days, .useCardDays) }
                }
                VStack(alignment: .leading, spacing: 0) {
                    ForEach(Array(card.rows.enumerated()), id: \.offset) { _, row in
                        pressable(row)
                    }
                }
                HStack(spacing: Space.blocks) {
                    if card.more > 0 { Phrase(UseWords.more(card.more), .chatQuiet) }
                    Spacer(minLength: 0)
                    if context.opens(.settings(.usage)) {
                        TextLink(UseWords.openUsage) {
                            let settings = SettingsWindow.of(
                                context.navigation, local: context.local)
                            settings.usage = card.usage
                            context.navigation.open(.settings(.usage))
                        }
                    }
                }
            }
            .padding(Space.inCard)
        }
        .frame(maxWidth: 560)
    }

    @ViewBuilder private func pressable(_ row: UseCardRow) -> some View {
        if let route = row.opens, context.opens(route) {
            Button {
                context.navigation.open(route)
            } label: {
                line(row)
            }
            .buttonStyle(.press(.row))
        } else {
            line(row)
        }
    }

    private func line(_ row: UseCardRow) -> some View {
        HStack(spacing: Space.blocks) {
            name(row.name).lineLimit(1).frame(width: nameWidth, alignment: .leading)
            GeometryReader { room in
                Rectangle().fill(Palette.teal)
                    // Never so thin that a small amount cannot be seen.
                    .frame(width: row.share > 0 ? max(2, room.size.width * row.share) : 0)
            }
            .frame(height: 10)
            .accessibilityHidden(true)
            Phrase(row.amount, .useCardAmount).monospacedDigit()
                .frame(width: amountWidth, alignment: .trailing)
        }
        .frame(minHeight: 34)
        .contentShape(Rectangle())
        .accessibilityElement(children: .combine)
    }

    @ViewBuilder private func name(_ name: UseRowName) -> some View {
        switch name {
        case .words(let words): Phrase(words, .chatDetailText)
        case .tool(let tool): RecordTextView(tool, role: .chatDetailText)
        case .text(let text):
            MarkedTextView(
                inRow: text, role: .chatDetailText, outsideLabel: ShellWords.fromOutside)
        }
    }
}
