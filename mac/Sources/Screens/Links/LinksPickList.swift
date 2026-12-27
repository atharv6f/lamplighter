// The list an "@" opens over the message box, of the chats, jobs and saved facts to
// link in the message ("Mention"). The owner types on while it is open: Down
// and Up move the highlight, Return picks, and Escape closes it.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The list over a chat's composer.
struct LinksPickList: View {
    let context: ScreenContext
    @Environment(\.chatPart) private var chat

    var body: some View {
        if let chat {
            LinksPickOver(picking: chat.chat, context: context)
        }
    }
}

/// The list over the home page's composer, for a chat's first message.
struct LinksHomePickList: View {
    let context: ScreenContext
    @Environment(\.homeStartState) private var start

    var body: some View {
        if let start {
            LinksPickOver(picking: start, context: context)
        }
    }
}

/// The list over a composer while an "@" and part of a name are typed in it.
private struct LinksPickOver: View {
    let picking: any LinkPicking
    let context: ScreenContext

    var body: some View {
        if let typed = picking.typedAfterAt {
            // A line of no height at the composer's top edge carries the card
            // above it, so what is typed stays in sight.
            Color.clear
                .frame(width: LinksPickCard.width, height: 0)
                .overlay(alignment: .bottomLeading) {
                    LinksPickCard(typed: typed, picking: picking, context: context)
                        .padding(.bottom, Space.blocks)
                        .fixedSize(horizontal: false, vertical: true)
                }
        }
    }
}

/// The list's card, which holds the read of what fits while it is open.
private struct LinksPickCard: View {
    let typed: String
    let picking: any LinkPicking
    let context: ScreenContext

    static let width: CGFloat = 400

    var body: some View {
        let shape = RoundedRectangle(cornerRadius: Radius.card)
        let state = context.source.loader.state(Calls.linkFind, asked)
        VStack(alignment: .leading, spacing: 0) { rows(state) }
            .padding(Space.related)
            .frame(width: Self.width, alignment: .leading)
            .background(shape.fill(Palette.sheet).dropShadow(.menu))
            .overlay(shape.strokeBorder(Palette.line))
            .liesOverThePage()
            .holdingRead(Calls.linkFind, asked, in: context.source.loader)
            .onChange(of: linksOffered(state), initial: true) { _, offered in
                if let offered { picking.links.offer(offered, for: typed) }
            }
            .onDisappear { picking.links.listGone() }
            .takesListKeys(
                close: picking.closeLinkList, move: picking.links.moveHighlight,
                press: picking.returnPicks ? { picking.pickHighlighted() } : nil)
    }

    private var asked: LinkFindParams {
        LinkFindParams(words: typed, session: picking.linksInto)
    }

    @ViewBuilder private func rows(_ state: ReadState<LinkFindReturns>) -> some View {
        let choices = linksOffered(state) ?? picking.links.shown
        if case .failed = state {
            Phrase(ReadWords.couldNotRead, .itemDetail).padding(Space.blocks)
        } else if choices.isEmpty, linksOffered(state) != nil {
            Phrase(LinksWords.nothingFits, .itemDetail).padding(Space.blocks)
        }
        ForEach(Array(choices.enumerated()), id: \.element.link) { index, choice in
            LinksPickRow(
                choice: choice, isHighlighted: index == picking.links.highlighted,
                detail: LinksWords.detail(of: choice, now: context.now(), in: context.zone)
            ) { picking.pick(choice) }
        }
    }
}

/// One thing the list offers: what it is, its name, and a line under it.
private struct LinksPickRow: View {
    let choice: LinkChoice
    let isHighlighted: Bool
    let detail: AppWords
    let pick: () -> Void

    var body: some View {
        Button(action: pick) {
            HStack(spacing: Space.blocks) {
                IconView(choice.thingKind.icon, size: .size16).foregroundStyle(Palette.teal)
                VStack(alignment: .leading, spacing: 0) {
                    RecordTextView(RecordText(choice.title), role: .detailValue).lineLimit(1)
                    HStack(spacing: Space.inControl) {
                        if choice.private { PrivateMark() }
                        Phrase(detail, .itemDetail)
                    }
                }
            }
            .padding(.horizontal, Space.blocks)
            .padding(.vertical, Space.related)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(
                RoundedRectangle(cornerRadius: Radius.control)
                    .fill(isHighlighted ? Palette.fill : .clear)
            )
            .contentShape(Rectangle())
        }
        .buttonStyle(.press(.card(radius: Radius.control)))
        .accessibilityAddTraits(isHighlighted ? .isSelected : [])
    }
}

/// The lock on a private thing, which VoiceOver reads as words.
struct PrivateMark: View {
    var body: some View {
        IconView(.lock, size: .size12)
            .foregroundStyle(Palette.ink3)
            .accessibilityElement()
            .accessibilityLabel(Text(verbatim: PrivateWords.title.text))
            .accessibilityAddTraits(.isImage)
    }
}

extension LinkedKind {
    /// The icon of a thing of this kind.
    var icon: Icon {
        switch self {
        case .fact: .memory
        case .artifact: .page
        case .job: .clock
        default: .talk
        }
    }
}
