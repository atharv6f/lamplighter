// Picking several chats in the side menu: the menu it starts from, how many
// are ticked with "Select all" beside it, a row with a tick box for every chat,
// and "Move", "Delete" and "Cancel" at the menu's foot, where they stay in view
// however long the list is.

import AppKit
import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The menu beside the side menu's lists: a new folder, picking several
/// chats, and deleting them all. It is the Mac's own menu: the side menu is
/// narrower than the app's, and would cut it off.
struct ChatsMenu: View {
    let state: SideMenuState
    let context: ScreenContext

    var body: some View {
        Menu {
            if context.makesFolders { newFolder }
            if context.managesChats {
                selectChats.disabled(state.everyChat.isEmpty)
                Divider()
                deleteAll.disabled(!canDeleteAll)
            }
        } label: {
            IconView(.more, size: .size15)
                .foregroundStyle(Palette.ink3)
                .frame(width: 26, height: 26)
                .contentShape(RoundedRectangle(cornerRadius: Radius.small))
        }
        .menuStyle(.button)
        .buttonStyle(.press(.mark(radius: Radius.small)))
        .menuIndicator(.hidden)
        .fixedSize()
        .help(Text(verbatim: ChatsInOrderWords.moreAboutChats.text))
        // Without an element of its own a menu drawn as an icon isn't there
        // at all for VoiceOver. It offers no press either, so what is in it
        // is among the element's actions.
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(Text(verbatim: ChatsInOrderWords.moreAboutChats.text))
        .accessibilityAddTraits(.isButton)
        .accessibilityActions {
            if context.makesFolders { newFolder }
            if context.managesChats, !state.everyChat.isEmpty { selectChats }
            if context.managesChats, canDeleteAll { deleteAll }
        }
    }

    private var newFolder: some View {
        Button(ChatsInOrderWords.newFolder.text) { context.chatsInOrder.nameAFolder() }
    }

    private var selectChats: some View {
        Button(ChatsInOrderWords.selectChats.text) { context.chatsInOrder.pick() }
    }

    private var deleteAll: some View {
        Button(ChatsInOrderWords.deleteAllChats.text, role: .destructive) {
            context.askToDelete(chats: state.everyChat.map(\.id), .all)
        }
    }

    private var canDeleteAll: Bool { !state.everyChat.isEmpty && state.hasEveryChat }
}

/// How many chats are ticked, in place of the switch between the lists, and
/// "Select all".
struct ChatPickHeading: View {
    let chats: [SideChat]
    let picking: ChatPicking

    var body: some View {
        let ticked = picking.ticked(among: chats).count
        SideHeading(ChatsInOrderWords.selected(ticked)) {
            Button {
                picking.tickAll(chats)
            } label: {
                Phrase(ChatsInOrderWords.selectAll, .pickAll)
            }
            .buttonStyle(.press(.link))
            .disabled(ticked == chats.count)
        }
    }
}

/// Every chat with its tick box. A Shift-click ticks all from the last one.
struct ChatPickRows: View {
    let chats: [SideChat]
    let picking: ChatPicking

    var body: some View {
        ForEach(chats, id: \.id) { chat in row(chat) }
    }

    private func row(_ chat: SideChat) -> some View {
        let isTicked = picking.isTicked(chat.id)
        return SideItem(
            level: .chat, isHere: false
        ) {
            if NSEvent.modifierFlags.contains(.shift) {
                picking.tick(through: chat.id, in: chats)
            } else {
                picking.toggle(chat.id)
            }
        } label: {
            HStack(spacing: Space.blocks) {
                TickBox(isTicked: isTicked)
                ChatsInOrderChatName(name: chat.name, role: .sideItem(level: .chat, isHere: false))
            }
        }
        .accessibilityAddTraits(isTicked ? .isSelected : [])
        .sideMenuRow(SideRow.chat(chat.id))
    }
}

/// What can be done with the chats ticked, and how the move of them went.
struct ChatPickActs: View {
    let chats: [SideChat]
    let picking: ChatPicking
    let context: ScreenContext
    @State private var move: PickedMove?
    /// The folder of the last "Move", for pressing it again.
    @State private var into: FolderId?

    init(chats: [SideChat], picking: ChatPicking, context: ScreenContext) {
        self.chats = chats
        self.picking = picking
        self.context = context
        _move = State(
            initialValue: context.acts.map { PickedMove(in: context.source.store, acts: $0) })
    }

    var body: some View {
        if let move {
            ChatsInOrderActAfter(control: move.control, zone: context.zone) {
                file(by: move, in: into)
            }
            .padding(.horizontal, Space.blocks)
            acts(move)
                .onChange(of: move.control.state) {
                    Task { await move.came(picked: picking) }
                }
        }
    }

    private var ticked: [SessionId] { picking.ticked(among: chats) }

    private func acts(_ move: PickedMove) -> some View {
        HStack(spacing: Space.related) {
            if context.source.store.facts?.offers("folders") == true {
                moveMenu(move).disabled(ticked.isEmpty)
            }
            ActButton(
                ChatsInOrderWords.deletePicked, kind: .line, height: .small, state: .ready
            ) {
                context.askToDelete(chats: ticked)
            }
            .disabled(ticked.isEmpty)
            Spacer(minLength: 0)
            Button {
                picking.end()
            } label: {
                Phrase(ChatsInOrderWords.stopPicking, .pickAct)
            }
            .buttonStyle(.press(.link))
        }
        .disabled(move.isGoing)
        .padding(.horizontal, Space.related)
    }

    /// "Move", as the Mac's own menu: the side menu is narrower than the
    /// app's, and would cut it off.
    private func moveMenu(_ move: PickedMove) -> some View {
        Menu {
            ForEach(folders, id: \.id) { folder in
                Button {
                    file(by: move, in: folder.id)
                } label: {
                    RecordTextView(RecordText(folder.name), role: .menuEntry)
                }
            }
            if !folders.isEmpty { Divider() }
            Button(ChatsInOrderWords.takeOutOfFolder.text) { file(by: move, in: nil) }
        } label: {
            Text(verbatim: ChatsInOrderWords.movePicked.text)
        }
        .menuStyle(.button)
        .buttonStyle(.canvas(.line, height: .small))
        .menuIndicator(.hidden)
        .fixedSize()
    }

    private var folders: [Folder] { foldersInOrder(context.source.store) }

    private func file(by move: PickedMove, in folder: FolderId?) {
        into = folder
        Task { await move.file(ticked, in: folder, picked: picking) }
    }
}

extension ScreenContext {
    /// Whether the owner can make a folder here. Not on the reader, which takes
    /// no act.
    @MainActor var makesFolders: Bool {
        acts != nil && source.store.facts?.offers("folders") == true
    }
}

extension TextRole {
    /// "Select all", beside how many are ticked.
    fileprivate static let pickAll = TextRole(.small.semibold, Palette.teal, oneLine: true)
    /// The way out of picking.
    fileprivate static let pickAct = TextRole(.body, Palette.ink2)
}
