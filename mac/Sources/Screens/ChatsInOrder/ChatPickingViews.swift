// Picking several chats in the side menu: "Pick" beside the "Chats" heading,
// a row with a tick box for every chat, and "Move", "Delete" and "Cancel" at the
// menu's foot, where they stay in view however long the list is.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// "Pick", which starts picking, or stops it.
struct ChatPickMark: View {
    let picking: ChatPicking

    var body: some View {
        Button {
            picking.pressPick()
        } label: {
            Phrase(ChatsInOrderWords.pick, picking.isOn ? .picking : .pickWord).padding(
                .horizontal, Space.inControl)
        }
        .buttonStyle(.press(.mark(radius: Radius.small)))
        .accessibilityAddTraits(picking.isOn ? .isSelected : [])
    }
}

/// Every chat with its tick box.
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
            picking.toggle(chat.id)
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
        HStack(spacing: 0) {
            if context.source.store.facts?.offers("folders") == true {
                moveMenu(move).disabled(ticked.isEmpty)
                Spacer(minLength: Space.inControl)
            }
            Button {
                context.askToDelete(chats: ticked)
            } label: {
                Phrase(ChatsInOrderWords.deletePicked, .pickAct)
            }
            .disabled(ticked.isEmpty)
            Spacer(minLength: Space.inControl)
            Button {
                picking.end()
            } label: {
                Phrase(ChatsInOrderWords.stopPicking, .pickAct)
            }
        }
        .buttonStyle(.press(.link))
        .disabled(move.isGoing)
        .padding(.horizontal, Space.blocks)
        .padding(.vertical, Space.blocks)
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
            Phrase(ChatsInOrderWords.movePicked, .pickAct)
        }
        .menuStyle(.button)
        .menuIndicator(.hidden)
        .fixedSize()
    }

    private var folders: [Folder] { foldersInOrder(context.source.store) }

    private func file(by move: PickedMove, in folder: FolderId?) {
        into = folder
        Task { await move.file(ticked, in: folder, picked: picking) }
    }
}

extension TextRole {
    /// "Pick" beside the side menu's "Chats".
    fileprivate static let pickWord = TextRole(.small, Palette.ink3)
    /// The same while chats are being picked.
    fileprivate static let picking = TextRole(.small.semibold, Palette.ink)
    /// What can be done with the chats picked.
    fileprivate static let pickAct = TextRole(.body, Palette.ink2)
}
