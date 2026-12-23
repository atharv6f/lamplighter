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

    /// What this area keeps for the window.
    @MainActor var chatsInOrder: ChatsInOrderWindow {
        ChatsInOrderWindow.of(navigation, local: local)
    }
}

/// The field for the name of the chat being renamed.
struct ChatRenameField: View {
    let session: Session
    let place: ChatRenaming
    let context: ScreenContext
    @State private var rename: ChatRename
    @FocusState private var typing: Bool

    init(session: Session, place: ChatRenaming, context: ScreenContext) {
        self.session = session
        self.place = place
        self.context = context
        // Begun here rather than when the field appears, so its first frame
        // already holds the name.
        let rename = ChatRename(session.id, acts: context.acts)
        rename.begin(from: session)
        _rename = State(initialValue: rename)
    }

    var body: some View {
        VStack(alignment: .leading, spacing: Space.related) {
            field
            if let control = rename.control {
                ChatsInOrderActAfter(control: control, zone: context.zone) { await save() }
                    .lineLimit(nil)
            }
        }
        .onChange(of: rename.renaming == nil) { _, closed in
            if closed { context.chatsInOrder.endRenaming(place) }
        }
        .onChange(of: typing) { before, _ in
            if before { leave() }
        }
        // Another page, or another chat's rename, took the field's place.
        .onDisappear {
            leave()
            context.chatsInOrder.endRenaming(place)
        }
    }

    private var field: some View {
        TextField(text: $rename.renaming.typedName) {
            Text(verbatim: ChatsInOrderWords.chatName.text)
        }
        .textFieldStyle(.plain)
        .labelsHidden()
        .textStyle(.body)
        // One line of its text tall, as `NamingField` holds its own.
        .frame(height: 20, alignment: .top)
        .foregroundStyle(Palette.ink)
        .padding(.vertical, Space.inControl)
        .padding(.horizontal, Space.related)
        .background(RoundedRectangle(cornerRadius: Radius.small).fill(Palette.bg))
        .overlay(
            RoundedRectangle(cornerRadius: Radius.small).strokeBorder(Palette.ink, lineWidth: 1.5)
        )
        .focused($typing)
        .takesTheKeyboard($typing)
        .accessibilityLabel(Text(verbatim: ChatsInOrderWords.chatName.text))
        .onSubmit { Task { await save() } }
        .onExitCommand { rename.cancel() }
    }

    private func save() async {
        await rename.save(over: session.name)
    }

    private func leave() {
        Task { await rename.leave(over: session.name) }
    }
}
