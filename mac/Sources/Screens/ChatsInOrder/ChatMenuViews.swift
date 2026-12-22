// The entries this area puts in a chat's own menu, in the canvas's order:
// "Replies go to" with this Mac and the phone, then "Rename", "Move to
// folder", "Export this chat" and "Delete this chat". "Rename" turns its
// entry into a field in place. "Move to folder" shows the folders in place of
// the entries, with a way back. Export and delete open this area's side
// panel and close the menu.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// "Replies go to": the chat's reply place, ticked, and the other one.
struct ChatMenuReplies: View {
    let context: ScreenContext
    @Environment(\.chatPart) private var part

    /// The part's view line.
    static let line = PartViewLine(line: ChatsInOrderRoutes.chatMenuReplies) { context in
        AnyView(ChatMenuReplies(context: context))
    }

    var body: some View {
        let window = ChatsInOrderWindow.of(context.navigation, local: context.local)
        if let part, !window.movingChat,
            let session = context.source.store.sessions[part.session]
        {
            ChatMenuPlaces(session: session, context: context)
                .id(ObjectIdentifier(context.source))
        }
    }
}

/// The two reply places of one chat, and the move's card and lines.
private struct ChatMenuPlaces: View {
    let session: Session
    let context: ScreenContext
    @State private var move: ChatReplyPlace

    init(session: Session, context: ScreenContext) {
        self.session = session
        self.context = context
        _move = State(initialValue: ChatReplyPlace(session.id, acts: context.acts))
    }

    var body: some View {
        MenuHeading(ChatsInOrderWords.repliesGoTo)
        place(.mac, ChatsInOrderWords.thisMac)
        place(.phone, ChatsInOrderWords.yourPhone)
        if let control = move.control {
            ChatsInOrderActAfter(control: control, zone: context.zone) {
                await move.move(
                    to: session.replyPlace == .mac ? .phone : .mac, from: session.replyPlace)
            }
            .padding(.horizontal, Space.blocks)
        }
        MenuRule()
    }

    private func place(_ place: Place, _ words: AppWords) -> some View {
        MenuEntry(words, mark: place == session.replyPlace ? .chosen : .none) {
            Task { await move.move(to: place, from: session.replyPlace) }
        }
        .disabled(move.control == nil)
    }
}

/// "Rename", or the field the chat is renamed in.
struct ChatMenuRename: View {
    let context: ScreenContext
    @Environment(\.chatPart) private var part

    /// The part's view line.
    static let line = PartViewLine(line: ChatsInOrderRoutes.chatMenuEntries) { context in
        AnyView(ChatMenuRename(context: context))
    }

    var body: some View {
        let window = ChatsInOrderWindow.of(context.navigation, local: context.local)
        if let part, !window.movingChat, context.acts != nil,
            let session = context.source.store.sessions[part.session]
        {
            ChatMenuRenameEntry(session: session, part: part, context: context)
                .id(ObjectIdentifier(context.source))
        }
    }
}

/// The entry, or its field while the chat is renamed.
private struct ChatMenuRenameEntry: View {
    let session: Session
    let part: ChatPartContext
    let context: ScreenContext
    @State private var rename: ChatRename

    init(session: Session, part: ChatPartContext, context: ScreenContext) {
        self.session = session
        self.part = part
        self.context = context
        _rename = State(initialValue: ChatRename(session.id, acts: context.acts))
    }

    var body: some View {
        if rename.renaming != nil {
            ChatsInOrderNameField(
                name: $rename.renaming.typedName, label: ChatsInOrderWords.chatName
            ) {
                Task { await save() }
            } cancel: {
                rename.cancel()
            }
            if let control = rename.control {
                ChatsInOrderActAfter(control: control, zone: context.zone) { await save() }
                    .padding(.horizontal, Space.blocks)
            }
        } else {
            MenuEntry(ChatsInOrderWords.rename) { rename.begin(from: session) }
        }
    }

    /// Saves the name, and closes the menu once the service took it.
    private func save() async {
        await rename.save(over: session.name)
        if rename.renaming == nil { part.closeMenu() }
    }
}

/// "Move to folder", and the folders it opens in place of the entries.
struct ChatMenuMove: View {
    let context: ScreenContext
    @Environment(\.chatPart) private var part

    /// The part's view line.
    static let line = PartViewLine(line: ChatsInOrderRoutes.chatMenuMove) { context in
        AnyView(ChatMenuMove(context: context))
    }

    var body: some View {
        let window = ChatsInOrderWindow.of(context.navigation, local: context.local)
        if let part, context.acts != nil,
            let session = context.source.store.sessions[part.session]
        {
            Group {
                if window.movingChat {
                    ChatMenuFolders(session: session, part: part, context: context)
                        .id(ObjectIdentifier(context.source))
                } else {
                    MenuEntry(ChatsInOrderWords.moveToFolder, mark: .opens) {
                        window.movingChat = true
                    }
                }
            }
            // The menu closed: it opens again at its entries.
            .onDisappear { window.movingChat = false }
        }
    }
}

/// The folders a chat can move to, the way out of its own, and a new one.
private struct ChatMenuFolders: View {
    let session: Session
    let part: ChatPartContext
    let context: ScreenContext
    @State private var move: ChatMove
    @State private var naming: Bool

    init(session: Session, part: ChatPartContext, context: ScreenContext) {
        self.session = session
        self.part = part
        self.context = context
        _move = State(initialValue: ChatMove(session.id, acts: context.acts))
        _naming = State(initialValue: context.local["chats.naming_folder"] == .bool(true))
    }

    var body: some View {
        let state = chatMoveState(session, store: context.source.store)
        let window = ChatsInOrderWindow.of(context.navigation, local: context.local)
        MenuBack(ChatsInOrderWords.moveToFolder) { window.movingChat = false }
        ForEach(state.folders, id: \.id) { folder in
            ChatMenuFolder(folder: folder) { file(in: folder.id) }
        }
        if state.canTakeOut {
            MenuEntry(ChatsInOrderWords.takeOutOfFolder) { file(in: nil) }
        }
        if let control = move.control {
            ChatsInOrderActAfter(control: control, zone: context.zone) {}
                .padding(.horizontal, Space.blocks)
        }
        MenuRule()
        if naming {
            NamingField(
                Bindable(move.naming).name, icon: .folder, label: ChatsInOrderWords.newFolderName,
                hint: ChatsInOrderWords.namingHint,
                onSave: {
                    Task {
                        await move.fileInANewFolder()
                        if move.control?.result != nil { part.closeMenu() }
                    }
                },
                onCancel: {
                    move.naming.close()
                    naming = false
                })
            if let control = move.naming.control {
                ChatsInOrderActAfter(control: control, zone: context.zone) {}
                    .padding(.horizontal, Space.blocks)
            }
        } else {
            MenuEntry(ChatsInOrderWords.newFolder, icon: .folderPlus) { naming = true }
        }
    }

    /// Files the chat, and closes the menu once the service did.
    private func file(in folder: FolderId?) {
        Task {
            await move.file(in: folder, from: session.folder)
            if move.control?.result != nil { part.closeMenu() }
        }
    }
}

/// A folder in the move's list: its mark, its name, and a tick on the
/// chat's own.
private struct ChatMenuFolder: View {
    let folder: ChatMoveFolder
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            HStack(spacing: Space.blocks) {
                IconView(.folder, size: .size16).foregroundStyle(Palette.ink3)
                RecordTextView(folder.name, role: .menuEntry)
                    .frame(maxWidth: .infinity, alignment: .leading)
                if folder.holdsTheChat {
                    IconView(.check, size: .size14).foregroundStyle(Palette.ink)
                }
            }
            .padding(.vertical, Space.related)
            .padding(.horizontal, Space.blocks)
            .contentShape(RoundedRectangle(cornerRadius: Radius.small))
        }
        .buttonStyle(.press(.row))
        .accessibilityAddTraits(folder.holdsTheChat ? .isSelected : [])
    }
}

/// "Export this chat" and "Delete this chat": each opens this area's side
/// panel beside the chat and closes the menu.
struct ChatMenuExportDelete: View {
    let context: ScreenContext
    @Environment(\.chatPart) private var part

    /// The part's view line: the same line as "Rename", drawn after "Move to
    /// folder".
    static let line = PartViewLine(line: ChatsInOrderRoutes.chatMenuEntries) { context in
        AnyView(ChatMenuExportDelete(context: context))
    }

    var body: some View {
        let window = ChatsInOrderWindow.of(context.navigation, local: context.local)
        if let part, !window.movingChat, context.acts != nil {
            MenuEntry(ChatsInOrderWords.exportThisChat) {
                window.chatPanel = .export(part.session)
                part.closeMenu()
            }
            MenuEntry(ChatsInOrderWords.deleteThisChat) {
                window.chatPanel = .delete(part.session)
                part.closeMenu()
            }
        }
    }
}

/// A one-line field in a menu, in place of its entry: Return saves, Escape
/// cancels, and the quiet line under it says so.
struct ChatsInOrderNameField: View {
    @Binding var name: String
    let label: AppWords
    let save: () -> Void
    let cancel: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: Space.inControl) {
            TextField(text: $name) { Text(verbatim: label.text) }
                .textFieldStyle(.plain)
                .labelsHidden()
                .textStyle(.body)
                .foregroundStyle(Palette.ink)
                .padding(.vertical, Space.inControl)
                .padding(.horizontal, Space.related)
                .background(RoundedRectangle(cornerRadius: Radius.small).fill(Palette.bg))
                .overlay(
                    RoundedRectangle(cornerRadius: Radius.small)
                        .strokeBorder(Palette.ink, lineWidth: 1.5)
                )
                // The menu held the keyboard; the field takes it as it opens.
                .takesTheKeysAsItOpens()
                .accessibilityLabel(Text(verbatim: label.text))
                .onSubmit(save)
                .onExitCommand(perform: cancel)
            Phrase(ChatsInOrderWords.namingHint, .menuHint)
                .padding(.horizontal, Space.related)
        }
        .padding(.vertical, Space.inControl)
        .padding(.horizontal, Space.inControl)
    }
}

extension TextRole {
    /// A folder's name as a menu's entry draws its words.
    static let menuEntry = TextRole(.body, Palette.ink)
    /// The quiet line under a field in a menu.
    static let menuHint = TextRole(.small, Palette.ink3)
}
