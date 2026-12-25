// The window's sheet that asks before a chat is deleted. "Delete" in the menu
// of a chat's row opens it, and so does "Delete this chat" in an open chat's
// menu. It names the chat, since a row's chat need not be the one shown.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

extension ScreenContext {
    /// "Delete": asks whether to delete the chat.
    @MainActor func beginDeleting(_ session: SessionId) {
        guard let acts, let shown = source.store.sessions[session] else { return }
        chatsInOrder.beginDeleting(shown, home: self.homeFolder, acts: acts)
    }

    /// The deletion the owner is being asked about.
    @MainActor var deletion: ChatDelete? {
        if let acts {
            chatsInOrder.beginSeededDelete(home: self.homeFolder, acts: acts, in: source.store)
        }
        return chatsInOrder.deletion(acts: acts, in: source.store)
    }

    /// The owner cancelled, or the chat is deleted.
    @MainActor func endDeleting() {
        chatsInOrder.endDeleting()
    }
}

/// "Delete this chat?": the chat's name, what goes for good, the folder its
/// copy goes to, and "Delete".
struct ChatDeleteSheet: View {
    @Bindable var deletion: ChatDelete
    let context: ScreenContext

    var body: some View {
        PageSheet(
            ChatsInOrderWords.deleteTitle, cancel: ChatsInOrderWords.cancel,
            action: { context.endDeleting() }
        ) {
            VStack(alignment: .leading, spacing: Space.related) {
                ChatsInOrderChatName(name: deletion.name, role: .itemTitle)
                Phrase(ChatsInOrderWords.deleteLead, .panelText)
            }
            ChatExportField(ChatsInOrderWords.exportACopyTo, folder: $deletion.folder)
            ActButton(
                ChatsInOrderWords.delete, kind: .remove,
                state: deletion.control.state == .sending ? .sending : .ready, action: press
            )
            .disabled(!deletion.canDelete)
            .frame(maxWidth: .infinity, alignment: .trailing)
            if let notYet = deletion.notYet {
                Phrase(notYet, .note)
            }
            ChatsInOrderActAfter(control: deletion.control, zone: context.zone) {
                await sendDelete()
            }
        }
    }

    private func press() {
        Task { await sendDelete() }
    }

    private func sendDelete() async {
        await deletion.delete(now: context.source.store.sessions[deletion.session]?.newestPos)
        if deletion.control.state == .done { context.endDeleting() }
    }
}
