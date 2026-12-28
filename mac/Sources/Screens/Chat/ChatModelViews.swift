// What came of a press in the menu beside the send button, over a chat's
// message box: the card that asks before the whole chat is sent out, and what
// the service said.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

extension ChatViews {
    /// What came of setting how a chat is answered.
    @MainActor static let modelCard = PartViewLine(line: ChatRoutes.modelCard) { context in
        AnyView(ChatModelCardPart(context: context))
    }
}

/// Above the message box: a refusal, or a card that asks.
private struct ChatModelCardPart: View {
    let context: ScreenContext
    @Environment(\.chatPart) private var part

    var body: some View {
        if let part {
            let model = part.chat.model
            if let asked = model.asked {
                WholeChatIsSent(asked: asked, chat: part.chat, context: context)
            }
            ModelUseAfter(presses: model.own.adding, zone: context.zone)
            if let set = model.set {
                SettingsActAfter(
                    control: set, zone: context.zone, confirm: { await set.pressConfirming() })
            }
            if let set = part.chat.answering.set {
                SettingsActAfter(
                    control: set, zone: context.zone, confirm: { await set.pressConfirming() })
            }
            NewChatsAfter(presses: part.chat.forNewChats, zone: context.zone)
        }
    }
}

/// The card before a chat on this Mac is given a paid model: whom the whole
/// chat is sent to, and the other things on this Mac that go with it.
private struct WholeChatIsSent: View {
    let asked: PickToConfirm
    let chat: OpenChat
    let context: ScreenContext

    var body: some View {
        ComposerNote {
            AccountLineView(SendingWords.wholeChat(to: asked.paid), role: .itemTitle)
            if let also = keptThingsRead(context.links(of: chat.session)) {
                JobsLineView(also, role: .note)
            }
        } actions: {
            Button(SendingWords.cancel.text) { chat.model.keep() }
                .buttonStyle(.canvas(.line, height: .small))
            Button {
                Task { await chat.model.sendOut() }
            } label: {
                // One plain text, which takes the button's own colour.
                Text(
                    AttributedString(NoAnswerWords.use.text)
                        + RecordTextView.drawn(asked.paid.model)
                )
                .lineLimit(1)
            }
            .buttonStyle(.canvas(.ink, height: .small))
        }
    }
}
