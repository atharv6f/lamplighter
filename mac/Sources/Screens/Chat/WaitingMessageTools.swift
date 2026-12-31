// Under a message that no run has read yet: change it, take it out, or have it
// answered now.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// "Edit", "Remove" and "Send now" under a waiting message.
struct WaitingMessageTools: View {
    let chat: OpenChat
    /// The run that reads it next, which "Send now" stops. Nil when it waits
    /// for other work.
    let run: RunId?
    @State private var waiting: MessageTakeBack

    init(message: ItemId, chat: OpenChat, run: RunId?, context: ScreenContext) {
        self.chat = chat
        self.run = run
        _waiting = State(initialValue: MessageTakeBack(message, in: chat, acts: context.acts))
    }

    var body: some View {
        HStack(spacing: Space.inCard) {
            tool(ChatWords.change, .edit) { type(await waiting.change()) }
            tool(ChatWords.remove, .delete) { await waiting.remove() }
            if let run {
                tool(ChatWords.sendNow, .send) { await chat.stopRun(run) }
                    .help(ChatWords.sendNowHelp.text)
            }
        }
        if let control = waiting.control,
            let after = actAfter(
                control.state, canTryAgain: control.canTryAgain,
                proofNotPossible: control.proofNotPossible)
        {
            ActAfterLines(after, drawing: [.tryAgain, .seeWhatWasSaved]) { offer in
                switch offer {
                case .tryAgain: Task { type(await waiting.tryAgain()) }
                case .seeWhatWasSaved: control.seeWhatWasSaved()
                case .pressAgain, .openWorkingChat: break
                }
            }
        }
    }

    private func tool(
        _ words: AppWords, _ icon: Icon, _ press: @escaping @MainActor () async -> Void
    ) -> some View {
        Button {
            Task { await press() }
        } label: {
            PressWords(words, icon: icon)
        }
        .buttonStyle(.press(.link))
    }

    /// The words are in the message box, so the keyboard goes there.
    private func type(_ isInTheBox: Bool) {
        if isInTheBox { typeInTheComposer() }
    }
}

@MainActor extension ScreenContext {
    /// Whether the service takes a waiting message back.
    var offersTakeBack: Bool {
        acts != nil && source.store.facts?.offers("safe_mode_messages") == true
    }
}
