// The field a chat is renamed in, where its name was: at the top of its page
// or in its row of the side menu. Return saves, Escape cancels, and going
// elsewhere saves what was typed. The field closes once the service took the
// name; one that did not go stays, with the lines that say so under it.

import Core
import Design
import LinkRecords
import SwiftUI

extension ScreenContext {
    /// Whether a chat can be renamed or deleted from here: the source takes
    /// acts, and its service lists these.
    @MainActor var managesChats: Bool {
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
        renaming(session).flatMap { chatsInOrder.rename(inTitleOf: session, acts: $0) }
    }

    /// The rename to draw in place of the chat's row.
    @MainActor func rename(inRowOf session: SessionId, pageIsOpen: Bool) -> ChatRename? {
        renaming(session).flatMap {
            chatsInOrder.rename(inRowOf: session, pageIsOpen: pageIsOpen, acts: $0)
        }
    }

    /// The chats whose rows stay listed when their folder closes.
    @MainActor var chatsKeptListed: Set<SessionId> {
        acts.map { chatsInOrder.chatsKeptListed(acts: $0) } ?? []
    }

    /// The window's page changed. Told by the window and not by a field that
    /// goes: a field also goes when its row moves to another folder, or while
    /// the chats are read again, and must not save a name half typed then.
    /// `listsChats` is whether the side menu with the chats is still there.
    @MainActor func leaveRenames(listsChats: Bool) {
        if !listsChats {
            chatsInOrder.leaveEveryRename()
        } else if let acts {
            chatsInOrder.leaveTitles(besides: chatSession(of: navigation.current), acts: acts)
        }
    }

    /// The window went to another source.
    @MainActor func leaveOtherSourcesRenames() {
        chatsInOrder.leaveSources(besides: acts)
    }

    /// The runner a rename of the chat goes through. None while its name
    /// cannot be a field, as while the service's chats are read again.
    @MainActor private func renaming(_ session: SessionId) -> ActRunner? {
        guard managesChats, let acts, let shown = source.store.sessions[session] else {
            return nil
        }
        chatsInOrder.beginSeededRename(of: shown, acts: acts)
        return acts
    }

    /// What this area keeps for the window.
    @MainActor var chatsInOrder: ChatsInOrderWindow {
        ChatsInOrderWindow.of(navigation, local: local)
    }
}

/// The field for the name of the chat being renamed.
struct ChatRenameField: View {
    @Bindable var rename: ChatRename
    /// The style of the words it takes the place of.
    let style: TextStyle
    let context: ScreenContext
    @FocusState private var typing: Bool

    init(rename: ChatRename, style: TextStyle, context: ScreenContext) {
        self.rename = rename
        self.style = style
        self.context = context
    }

    var body: some View {
        VStack(alignment: .leading, spacing: Space.related) {
            field
            ChatsInOrderActAfter(control: rename.control, zone: context.zone) {
                await rename.save()
            }
            .lineLimit(nil)
            // Most controls are off while nothing can be sent. This one stays,
            // or the field would go while the owner types, so it says so.
            if rename.control.state == .ended(.notSent) {
                Phrase(ChatsInOrderWords.nameNotSaved, .note).lineLimit(nil)
                TextLink(ActWords.offer(.pressAgain)) { Task { await rename.save() } }
            }
        }
        .onChange(of: typing) { before, _ in
            if before { leave() } else { rename.tookTheKeyboard() }
        }
        // AppKit leaves the keyboard in the field on a press on an empty part
        // of the window, and a field that came back has no keyboard to lose.
        .onPressOutside {
            typing = false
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
        .background(RoundedRectangle(cornerRadius: Radius.small).fill(Palette.sheet))
        .overlay(
            RoundedRectangle(cornerRadius: Radius.small).strokeBorder(Palette.ink, lineWidth: 1.5)
        )
        .focused($typing)
        .background {
            if rename.takesTheKeyboard {
                Color.clear.takesTheKeyboard($typing).id(rename.timesOpened)
            }
        }
        .accessibilityLabel(Text(verbatim: ChatsInOrderWords.chatName.text))
        .onSubmit { Task { await rename.save() } }
        .onExitCommand { rename.cancel() }
        // Once the name is saved or dropped, the owner goes on with their
        // message. The field also goes with its row to another folder, or
        // while the chats are read again, with the name half typed.
        .takesTheKeyboardFromTheComposer(givesItBackWhen: { rename.isOver })
    }

    /// The owner went elsewhere in the window. A field that loses the keyboard
    /// because the chat's record went saves nothing.
    private func leave() {
        guard context.managesChats, context.source.store.sessions[rename.session] != nil else {
            return
        }
        Task { await rename.leave() }
    }
}
