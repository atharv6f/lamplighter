// The window's side menu, drawn from its state: the app's name with the lamp
// and the search beside it, a new chat and the places, then one of two lists,
// the chats in their folders or what needs the owner, and the settings. Among
// the chats it says when there are none, that they could not be read, or that
// they are loading while none is in yet. While several are being picked, every
// chat has a tick box there. A row picks a top route; a row whose route the
// gate refuses is drawn disabled. While the service is not up, what needs the
// owner is what was saved when it stopped, its number and dots in grey.

import AppKit
import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The side menu of one shell. `readChatsAgain` is the owner's "Try again"
/// after the read of the chats failed.
struct ShellSideMenu: View {
    let state: SideMenuState
    let navigation: Navigation
    /// The side menu's parts the gate plugged in, and what their views are
    /// handed.
    let parts: [PartLine]
    let context: ScreenContext
    let readChatsAgain: @MainActor () -> Void

    var body: some View {
        SideMenu(shown: here) {
            brand
        } places: {
            fixedRow(ShellWords.newChat, icon: .newChat, row: .newChat, to: .home)
            ForEach(state.places, id: \.self) { place in
                fixedRow(
                    ShellWords.place(place), icon: place.icon, row: .place(place), to: place.route)
            }
        } tabs: {
            if isPicking {
                ChatPickHeading(chats: state.everyChat, picking: picking)
            } else if listsAnything {
                lists
            }
        } list: {
            if isPicking {
                ChatPickRows(chats: state.everyChat, picking: picking)
            } else if list == .needsYou {
                needs
            } else if listsChats {
                // Rows another area plugs in above the chats, such as the
                // naming field of a new folder.
                PartsHost(kind: .sideFolders, plugged: parts, context: context)
                chatRows
                PartsHost(kind: .sideChats, plugged: parts, context: context)
            }
        } foot: {
            if isPicking {
                ChatPickActs(chats: state.everyChat, picking: picking, context: context)
                    .id(ObjectIdentifier(context.source))
            } else {
                fixedRow(
                    ShellWords.settings, icon: .settings, row: .settings, to: .settings(.general))
            }
        }
    }

    /// The name with the lamp, and the search.
    private var brand: some View {
        HStack(spacing: 0) {
            SideBrand(
                ShellWords.appName, line: state.lamp.line, lamp: state.lamp.light.dot,
                isHere: here == .brand
            ) { navigation.openTop(.status) }
            .disabled(state.closed.contains(.brand))
            IconButton(.search, ShellWords.search, tip: ShellWords.searchTip) {
                navigation.openTop(.search)
            }
            .disabled(state.closed.contains(.search))
        }
    }

    /// The switch between the lists, and the menu of what can be done with
    /// the chats.
    private var lists: some View {
        HStack(spacing: Space.inControl) {
            SideTabs(
                ChatsInOrderWords.lists,
                tabs: [
                    SideTab(SideList.chats, ShellWords.chats),
                    SideTab(
                        .needsYou, NeedsYouWords.needsYou, count: state.needsYou.count,
                        live: state.live),
                ], shown: list
            ) { context.chatsInOrder.list = $0 }
            if listsChats, context.makesFolders || context.managesChats {
                ChatsMenu(state: state, context: context)
            }
        }
    }

    private var list: SideList { context.chatsInOrder.list }

    /// The row whose page is open, in the list shown.
    private var here: SideRow? { state.here(in: list) }

    private var listsChats: Bool { state.showsChats || state.showsFolders }

    private var listsAnything: Bool { listsChats || !state.needsYou.isEmpty }

    private var picking: ChatPicking { context.chatsInOrder.picking }

    private var isPicking: Bool { context.managesChats && picking.isOn && state.showsChats }

    /// What needs the owner.
    @ViewBuilder private var needs: some View {
        if state.needsYou.isEmpty { SideNote(NeedsYouWords.nothing) }
        ForEach(state.needsYou, id: \.place) { row in
            needRow(row).sideMenuRow(SideRow.needsYou(row.place))
        }
    }

    /// One row of what needs the owner. A chat keeps its menu here, so it can
    /// be renamed or deleted wherever the side menu lists it.
    @ViewBuilder private func needRow(_ row: NeedsYouRow) -> some View {
        let isHere = here == .needsYou(row.place)
        let item = SideNeedItem(icon: row.place.icon, isHere: isHere) {
            navigation.openTop(row.place.page)
        } name: {
            ChatName(name: row.name, role: .sideNeedName)
        } need: {
            NeedsYouTextView(
                text: row.need, role: state.live ? .sideNeed : .sideNeedSaved, inRow: true)
        }
        if case .chat(let chat) = row.place {
            managed(chat, level: .chat, isHere: isHere, dotsAt: .topTrailing) { item }
        } else {
            item
        }
    }

    @ViewBuilder private var chatRows: some View {
        let folders = state.showsFolders ? state.folders : []
        let chats = state.showsChats ? state.chats : []
        if state.chatsRead == .failed {
            SideNote(ReadWords.couldNotRead)
            TextLink(ReadWords.tryAgain, icon: .tryAgain, action: readChatsAgain)
                .padding(.horizontal, Space.blocks)
        } else if folders.isEmpty && chats.isEmpty && state.chatsRead == .held {
            SideNote(ShellWords.noChatsYet)
        } else if chats.isEmpty && state.chatsRead == .loading {
            SideNote(ShellWords.loadingChats)
        }
        ForEach(folders, id: \.id) { folder in
            SideItem(
                icon: .folder, level: .chat, isHere: here == .folder(folder.id),
                mark: folder.hidesAsking ? askingMark : .none
            ) {
                navigation.openTop(.folder(folder.id))
            } label: {
                RecordTextView(
                    folder.name,
                    role: .sideItem(level: .chat, isHere: here == .folder(folder.id)))
            }
            .folderMenu(folder, state: state, context: context)
            .sideMenuRow(SideRow.folder(folder.id))
            ForEach(state.showsChats ? folder.chats : [], id: \.id) { chat in
                chatRow(chat, level: .chatInFolder)
            }
            // An open folder with no chats says so as the empty menu does.
            if folder.isOpen, folder.chats.isEmpty, state.showsChats, state.chatsRead == .held {
                SideNote(ShellWords.noChatsYet).padding(.leading, Space.inCard)
            }
        }
        if !folders.isEmpty {
            Spacer().frame(height: 6)
        }
        ForEach(chats, id: \.id) { chat in
            chatRow(chat, level: .chat)
        }
    }

    private func chatRow(_ chat: SideChat, level: SideItemLevel) -> some View {
        managed(chat.id, level: level, isHere: here == .chat(chat.id)) {
            chatItem(chat, level: level)
        }
        .sideMenuRow(SideRow.chat(chat.id))
    }

    /// A chat's row, with "Rename", "Select" and "Delete" in its menu, or the field the
    /// chat is renamed in.
    @ViewBuilder private func managed(
        _ chat: SessionId, level: SideItemLevel, isHere: Bool, dotsAt place: Alignment = .trailing,
        @ViewBuilder row: () -> some View
    ) -> some View {
        if !context.managesChats {
            row()
        } else if let rename = context.rename(inRowOf: chat, pageIsOpen: isHere) {
            ChatRenameField(
                rename: rename, style: isHere ? .body.semibold : .body, context: context
            )
            .sideItemField(level: level)
        } else {
            row().rowMenu(ChatWords.more, at: place, inset: Space.related) {
                Button(ChatsInOrderWords.rename.text) { context.beginRenaming(chat, in: .row) }
                Button(ChatsInOrderWords.select.text) { context.chatsInOrder.pick([chat]) }
                DeleteEntry { context.askToDelete(chat: chat) }
            }
        }
    }

    private func chatItem(_ chat: SideChat, level: SideItemLevel) -> some View {
        let isHere = here == .chat(chat.id)
        return SideItem(
            level: level, isHere: isHere, mark: chat.asking ? askingMark : .none
        ) {
            // A Command-click starts picking with this chat, as it selects one
            // more in the Finder.
            if context.managesChats, NSEvent.modifierFlags.contains(.command) {
                context.chatsInOrder.pick([chat.id])
            } else {
                navigation.openTop(.chat(chat.id))
            }
        } label: {
            ChatName(name: chat.name, role: .sideItem(level: level, isHere: isHere))
        }
    }

    private func fixedRow(
        _ words: AppWords, icon: Icon, row: SideRow, to route: Route
    ) -> some View {
        SideItem(words, icon: icon, isHere: here == row) {
            navigation.openTop(route)
        }
        .disabled(state.closed.contains(row))
        .tourSpot(.sideRow, when: state.here == row)
    }

    /// The dot of something asking, with what VoiceOver says for it.
    private var askingMark: SideMark {
        state.live ? .asking(ShellWords.isAsking) : .wasAsking(ShellWords.wasAsking)
    }
}

extension View {
    /// Gives a folder's row its menu: its name, its chats together, and the
    /// folder itself. None where the owner can't change a folder.
    @ViewBuilder fileprivate func folderMenu(
        _ folder: SideFolder, state: SideMenuState, context: ScreenContext
    ) -> some View {
        if context.canDelete(by: Calls.folderRemove) {
            rowMenu(DeletingWords.more, inset: Space.related) {
                Button(ChatsInOrderWords.rename.text) {
                    context.chatsInOrder.folderToRename = folder.id
                    context.navigation.openTop(.folder(folder.id))
                }
                if context.managesChats, !folder.everyChat.isEmpty {
                    Button(ChatsInOrderWords.selectItsChats.text) {
                        context.chatsInOrder.pick(folder.everyChat)
                    }
                    Divider()
                    Button(
                        ChatsInOrderWords.deleteItsChats(folder.everyChat.count).text,
                        role: .destructive
                    ) {
                        context.askToDelete(chats: folder.everyChat, .inFolder, folder: folder.id)
                    }
                    .disabled(!state.hasEveryChat)
                }
                Button(ChatsInOrderWords.deleteFolder.text, role: .destructive) {
                    context.askToDelete(folder: folder.id)
                }
            }
        } else {
            self
        }
    }
}

extension NeedsYouPlace {
    /// The icon of what waits.
    fileprivate var icon: Icon {
        switch self {
        case .chat: .talk
        case .job: .clock
        case .account: .link
        case .status: .bell
        }
    }
}

/// A chat's name, a job's or an account's in its row: the name the owner gave
/// it, its first words, or the app's own words when it has neither.
private struct ChatName: View {
    let name: SideChatName
    let role: TextRole

    var body: some View {
        switch name {
        case .named(let words): RecordTextView(words, role: role)
        case .firstWords(let words):
            MarkedTextView(inRow: words, role: role, outsideLabel: ShellWords.fromOutside)
        case .unnamed: Phrase(ShellWords.unnamedChat, role)
        }
    }
}

extension LampLight {
    /// The dot that draws the lamp.
    var dot: DotKind {
        switch self {
        case .ring: .unknown
        case .lit: .lamp
        case .needs: .lampNeeds
        case .held: .lampHold
        }
    }
}

extension SidePlace {
    /// The place's icon.
    fileprivate var icon: Icon {
        switch self {
        case .jobs: .clock
        case .artifacts: .stacked
        case .memory: .memory
        case .skills: .book
        case .connections: .link
        }
    }

    /// The top route the place opens.
    var route: Route {
        switch self {
        case .jobs: .jobs
        case .artifacts: .artifacts
        case .memory: .memory
        case .skills: .skills
        case .connections: .connections
        }
    }
}
