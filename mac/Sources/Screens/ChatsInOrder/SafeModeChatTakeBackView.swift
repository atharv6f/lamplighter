// Under a message kept in safe mode, beside the chat's own line that says so:
// "Take it back". The chat then draws the message as taken back.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// "Take it back", under the kept message the row is drawn for.
struct SafeModeChatTakeBackView: View {
    let context: ScreenContext
    @Environment(\.chatPart) private var part
    @Environment(\.chatMessage) private var message

    /// The part's view line.
    static let line = PartViewLine(line: ChatsInOrderRoutes.safeModeTakeBack) { context in
        AnyView(SafeModeChatTakeBackView(context: context))
    }

    var body: some View {
        if let part, let message, context.acts != nil {
            SafeModeChatTakeBackControl(
                message: ItemId(rawValue: message.id), session: part.session, context: context
            )
            .id(message.id)
        }
    }
}

/// The control and the lines after it.
private struct SafeModeChatTakeBackControl: View {
    let context: ScreenContext
    @State private var takeBack: SafeModeChatTakeBack

    init(message: ItemId, session: SessionId, context: ScreenContext) {
        self.context = context
        _takeBack = State(
            initialValue: SafeModeChatTakeBack(message, in: session, acts: context.acts))
    }

    var body: some View {
        Button(ChatsInOrderWords.takeItBack.text) { Task { await takeBack.takeBack() } }
            .buttonStyle(.canvas(.line, height: .small))
        if let control = takeBack.control {
            ChatsInOrderActAfter(control: control, zone: context.zone) {
                await takeBack.takeBack()
            }
        }
    }
}
