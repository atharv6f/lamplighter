// The box at the foot of the page of a job, a fact or a skill, where the owner
// types without opening a chat first.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The box, with what the last message from it came to above it.
struct PageChatBox<After: View, Controls: View>: View {
    let prompt: AppWords
    @Binding var draft: String
    let maySend: Bool
    let send: () -> Void
    @ViewBuilder let after: After
    @ViewBuilder let controls: Controls

    var body: some View {
        VStack(alignment: .leading, spacing: Space.blocks) {
            after
            Composer(
                ChatWords.message, prompt: prompt, text: $draft, onReturn: send,
                controls: { controls },
                send: {
                    SendButton(.send, ChatWords.send, tip: ActWords.sendTip, action: send)
                        .disabled(!maySend)
                })
        }
    }
}

/// The box whose message starts a new chat on the page's thing.
struct PageChatStartBox<Controls: View>: View {
    let prompt: AppWords
    @Bindable var start: PageChatStart
    let context: ScreenContext
    @ViewBuilder let controls: Controls

    init(
        _ prompt: AppWords, start: PageChatStart, context: ScreenContext,
        @ViewBuilder controls: () -> Controls = { EmptyView() }
    ) {
        self.prompt = prompt
        self.start = start
        self.context = context
        self.controls = controls()
    }

    var body: some View {
        PageChatBox(
            prompt: prompt, draft: $start.draft,
            maySend: start.hasMessage && start.control?.state.isAtAnEnd == true, send: send
        ) {
            PageChatStartAfter(start: start, zone: context.zone, sendAgain: send)
        } controls: {
            controls
        }
        .off(context.acts == nil ? ActWords.notRunning : nil)
    }

    private func send() {
        Task { await start.send() }
    }
}

/// What a start came to, when it did not open its chat.
struct PageChatStartAfter: View {
    let start: PageChatStart
    let zone: DrawingZone
    let sendAgain: @MainActor () -> Void

    var body: some View {
        if let control = start.control {
            PageActAfter(
                control: control, zone: zone, confirm: { await start.confirm() },
                tryAgain: { await start.tryAgain() }, pressAgain: sendAgain)
        }
    }
}
