// The field a chat is renamed in, where its name was: at the top of its page
// or in its row of the side menu. Return saves, Escape cancels, and going
// elsewhere saves what was typed. The field closes once the service took the
// name; one that did not go stays, with the lines that say so under it.

import Core
import Design
import LinkRecords
import SwiftUI

extension ScreenContext {
    /// Whether a chat can be renamed from here: the source takes acts, and
    /// its service lists this one.
    @MainActor var renamesChats: Bool {
        acts != nil
            && source.store.facts?.offers(Calls.sessionRename.row.capability) == true
    }

    /// "Rename": opens the field for the chat's name.
    @MainActor func beginRenaming(_ session: SessionId, in place: ChatRenamePlace) {
        guard let acts, let shown = source.store.sessions[session] else { return }
        chatsInOrder.beginRenaming(shown, in: place, acts: acts)
    }

    /// The rename to draw in place of the chat's title.
    @MainActor func rename(inTitleOf session: SessionId) -> ChatRename? {
        guard isRenamed(session) else { return nil }
        return chatsInOrder.rename(inTitleOf: session)
    }

    /// The rename to draw in place of the chat's row.
    @MainActor func rename(inRowOf session: SessionId, pageIsOpen: Bool) -> ChatRename? {
        guard isRenamed(session) else { return nil }
        return chatsInOrder.rename(inRowOf: session, pageIsOpen: pageIsOpen)
    }

    /// Whether the chat's name can be a field now. It cannot while the
    /// service's chats are being read again.
    @MainActor private func isRenamed(_ session: SessionId) -> Bool {
        guard renamesChats, let acts, let shown = source.store.sessions[session] else {
            return false
        }
        chatsInOrder.beginSeededRename(of: shown, acts: acts)
        return true
    }

    /// What this area keeps for the window.
    @MainActor private var chatsInOrder: ChatsInOrderWindow {
        ChatsInOrderWindow.of(navigation, local: local)
    }
}

/// The field for the name of the chat being renamed.
struct ChatRenameField: View {
    @Bindable var rename: ChatRename
    /// Where this field is drawn. A name that did not go from the title is
    /// drawn in the row while another page is open.
    let place: ChatRenamePlace
    /// The style of the words it takes the place of.
    let style: TextStyle
    let context: ScreenContext
    @FocusState private var typing: Bool

    var body: some View {
        VStack(alignment: .leading, spacing: Space.related) {
            field
            ChatsInOrderActAfter(control: rename.control, zone: context.zone) {
                await rename.save()
            }
            .lineLimit(nil)
        }
        .onChange(of: typing) { before, _ in
            if before { leave() }
        }
        .onDisappear {
            // Opened in the other place, the rename goes on there.
            guard rename.place == place else { return }
            rename.fieldWent()
            leave()
        }
    }

    private var field: some View {
        TextField(text: $rename.typed) {
            Text(verbatim: ChatsInOrderWords.chatName.text)
        }
        .textFieldStyle(.plain)
        .labelsHidden()
        .textStyle(style)
        // As tall as the line of words it takes the place of. Left to itself
        // the field is a little taller, and moved the rows under it.
        .frame(height: 18, alignment: .top)
        .foregroundStyle(Palette.ink)
        .padding(.vertical, Space.inControl)
        .padding(.horizontal, Space.related)
        .background(RoundedRectangle(cornerRadius: Radius.small).fill(Palette.bg))
        .overlay(
            RoundedRectangle(cornerRadius: Radius.small).strokeBorder(Palette.ink, lineWidth: 1.5)
        )
        .focused($typing)
        .background {
            if rename.takesTheKeyboard { Color.clear.takesTheKeyboard($typing) }
        }
        // A press on an empty part of the window leaves the keyboard here.
        .onPressOutside { typing = false }
        .accessibilityLabel(Text(verbatim: ChatsInOrderWords.chatName.text))
        .onSubmit { Task { await rename.save() } }
        .onExitCommand { rename.cancel() }
    }

    /// The owner went elsewhere. The field also goes when the chat's record
    /// does, as the service's chats are read again: that is no move of the
    /// owner's, and must not save a name half typed.
    private func leave() {
        guard context.renamesChats, context.source.store.sessions[rename.session] != nil else {
            return
        }
        Task { await rename.leave() }
    }
}
