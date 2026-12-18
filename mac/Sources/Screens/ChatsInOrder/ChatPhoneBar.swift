// Above the composer of a chat whose replies go to the phone: a bar that
// says so, with "Carry on here", which moves the chat's replies to this Mac
// once the owner pressed the service's card.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The bar, while the chat's reply place is the phone.
struct ChatPhoneBar: View {
    let context: ScreenContext
    @Environment(\.chatPart) private var part

    /// The part's view line.
    static let line = PartViewLine(line: ChatsInOrderRoutes.chatPhoneBar) { context in
        AnyView(ChatPhoneBar(context: context))
    }

    var body: some View {
        if let part, let session = context.source.store.sessions[part.session],
            chatPhoneBarShows(session)
        {
            ChatPhoneBarRow(session: session.id, context: context)
                .id(ObjectIdentifier(context.source))
        }
    }
}

/// The bar's words and its control, with the move's card and lines.
private struct ChatPhoneBarRow: View {
    let context: ScreenContext
    @State private var move: ChatReplyPlace

    init(session: SessionId, context: ScreenContext) {
        self.context = context
        _move = State(initialValue: ChatReplyPlace(session, acts: context.acts))
    }

    var body: some View {
        VStack(alignment: .leading, spacing: Space.related) {
            HStack(spacing: Space.blocks) {
                Phrase(ChatsInOrderWords.repliesGoToPhone, .panelText)
                    .frame(maxWidth: .infinity, alignment: .leading)
                if move.control != nil {
                    Button(ChatsInOrderWords.carryOnHere.text) {
                        Task { await move.carryOnHere() }
                    }
                    .buttonStyle(.canvas(.line, height: .small))
                }
            }
            .padding(.vertical, Space.blocks)
            .padding(.leading, Space.inCard)
            .padding(.trailing, Space.inCard)
            .background(RoundedRectangle(cornerRadius: Radius.card).fill(Palette.fill))
            if let control = move.control {
                ChatsInOrderActAfter(control: control, zone: context.zone) {
                    await move.carryOnHere()
                }
            }
        }
    }
}
