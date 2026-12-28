// The window's side menu, drawn from its state: the app's name with the lamp,
// a new chat and search, what needs the owner, the places, the chats in their
// folders, and the settings. Under "Chats" it says when there are none, that
// they could not be read, or that they are loading while none is in yet. While
// several are being picked, every chat has a tick box there. A row picks a top
// route; a row whose route the gate refuses is drawn disabled. While the
// service is not up, what needs the owner is what was saved when it stopped,
// its dots in grey.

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
    /// Whether the rows past the first few of what needs the owner are shown.
    @State private var showsEveryNeed = false

    var body: some View {
        SideMenu(shown: state.here) {
            SideBrand(
                ShellWords.appName, line: state.lamp.line, lamp: state.lamp.light.dot,
                isHere: state.here == .brand
            ) { navigation.openTop(.status) }
            .disabled(state.closed.contains(.brand))
        } top: {
            fixedRow(ShellWords.newChat, icon: .newChat, row: .newChat, to: .home)
            fixedRow(ShellWords.search, icon: .search, row: .search, to: .search)
        } needs: {
            // While chats are picked they are all in one list below, which has
            // the room.
            if !state.needsYou.isEmpty, !isPicking { needs }
        } places: {
            ForEach(state.places, id: \.self) { place in
                fixedRow(
                    ShellWords.place(place), icon: place.icon, row: .place(place), to: place.route)
            }
        } chats: {
            if state.showsChats || state.showsFolders {
                SideHeading(ShellWords.chats) {
                    PartsHost(kind: .sideChatsHeading, plugged: parts, context: context)
                    if context.managesChats, !state.everyChat.isEmpty {
                        ChatPickMark(picking: picking)
                    }
                }
                // Rows another area plugs in above the chats, such as the
                // naming field of a new folder.
                PartsHost(kind: .sideFolders, plugged: parts, context: context)
                if isPicking {
                    ChatPickRows(chats: state.everyChat, picking: picking)
                } else {
                    chatRows
                }
                PartsHost(kind: .sideChats, plugged: parts, context: context)
            }
        } foot: {
            if isPicking {
                ChatPickActs(chats: state.everyChat, picking: picking, context: context)
                    .id(ObjectIdentifier(context.source))
            }
            fixedRow(ShellWords.settings, icon: .settings, row: .settings, to: .settings(.general))
        }
    }

    private var picking: ChatPicking { context.chatsInOrder.picking }

    private var isPicking: Bool { context.managesChats && picking.isOn && state.showsChats }

    /// What needs the owner: the first few rows, and the rest once asked for.
    /// The row of the open page is always among those shown.
    private var needs: some View {
        let first = state.needsYou.prefix(needsShownAtFirst)
        let opened = state.needsYou.dropFirst(needsShownAtFirst).contains {
            state.here == .needsYou($0.place)
        }
        let shown = showsEveryNeed || opened ? state.needsYou[...] : first
        return SideNeeds(NeedsYouWords.needsYou) {
            ForEach(shown, id: \.place) { row in
                needRow(row).sideMenuRow(SideRow.needsYou(row.place))
            }
            if shown.count < state.needsYou.count {
                TextLink(NeedsYouWords.more(state.needsYou.count - shown.count)) {
                    showsEveryNeed = true
                }
                .padding(.leading, sideNeedWordsInset)
            }
        }
    }

    /// One row of what needs the owner. A chat keeps its menu here, so it can
    /// be renamed or deleted wherever the side menu lists it.
    @ViewBuilder private func needRow(_ row: NeedsYouRow) -> some View {
        let isHere = state.here == .needsYou(row.place)
        let item = SideNeedItem(isHere: isHere, live: state.live) {
            navigation.openTop(row.place.page)
        } name: {
            ChatName(name: row.name, role: .sideNeedName)
        } need: {
            NeedsYouTextView(text: row.need, role: .sideNeed, inRow: true)
        }
        if case .chat(let chat) = row.place {
            managed(chat, level: .chat, isHere: isHere) { item }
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
                icon: .folder, level: .chat, isHere: state.here == .folder(folder.id)
            ) {
                navigation.openTop(.folder(folder.id))
            } label: {
                RecordTextView(
                    folder.name,
                    role: .sideItem(level: .chat, isHere: state.here == .folder(folder.id)))
            }
            .deletable(context.canDelete(by: Calls.folderRemove), inset: Space.related) {
                context.askToDelete(folder: folder.id)
            }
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
        managed(chat.id, level: level, isHere: state.here == .chat(chat.id)) {
            chatItem(chat, level: level)
        }
        .sideMenuRow(SideRow.chat(chat.id))
    }

    /// A chat's row, with "Rename" and "Delete" in its menu, or the field the
    /// chat is renamed in.
    @ViewBuilder private func managed(
        _ chat: SessionId, level: SideItemLevel, isHere: Bool, @ViewBuilder row: () -> some View
    ) -> some View {
        if !context.managesChats {
            row()
        } else if let rename = context.rename(inRowOf: chat, pageIsOpen: isHere) {
            ChatRenameField(
                rename: rename, style: isHere ? .body.semibold : .body, context: context
            )
            .sideItemField(level: level)
        } else {
            row().rowMenu(ChatWords.more, inset: Space.related) {
                Button(ChatsInOrderWords.rename.text) { context.beginRenaming(chat, in: .row) }
                DeleteEntry { context.askToDelete(chat: chat) }
            }
        }
    }

    private func chatItem(_ chat: SideChat, level: SideItemLevel) -> some View {
        let isHere = state.here == .chat(chat.id)
        return SideItem(
            level: level, isHere: isHere, mark: chat.asking ? askingMark : .none,
            privateMark: chat.isPrivate ? ShellWords.privateChat : nil
        ) {
            navigation.openTop(.chat(chat.id))
        } label: {
            ChatName(name: chat.name, role: .sideItem(level: level, isHere: isHere))
        }
    }

    private func fixedRow(
        _ words: AppWords, icon: Icon, row: SideRow, to route: Route
    ) -> some View {
        SideItem(words, icon: icon, isHere: state.here == row) {
            navigation.openTop(route)
        }
        .disabled(state.closed.contains(row))
    }

    /// The dot of something asking, with what VoiceOver says for it.
    private var askingMark: SideMark {
        state.live ? .asking(ShellWords.isAsking) : .wasAsking(ShellWords.wasAsking)
    }
}

/// How many rows of what needs the owner show before the rest are asked for.
private let needsShownAtFirst = 5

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
        case .developer: .code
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
        case .developer: .developer
        }
    }
}
