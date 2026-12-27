// The window's side menu, drawn from its state: the app's name with the lamp,
// a new chat and search, the places, the chats in their folders, and the
// settings. Under "Chats" it says when there are none, that they could not
// be read, or that they are loading while none is in yet. While several are
// being picked, every chat has a tick box there. A row picks a top route; a
// row whose route the gate refuses is drawn disabled. While the service is not
// up, its counts and dots are the ones saved when it stopped, in grey.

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
        SideMenu(shown: state.here) {
            SideBrand(
                ShellWords.appName, line: state.lamp.line, lamp: state.lamp.light.dot,
                tone: state.lamp.tone.brand, isHere: state.here == .brand
            ) { navigation.openTop(.status) }
            .disabled(state.closed.contains(.brand))
        } top: {
            fixedRow(ShellWords.newChat, icon: .newChat, row: .newChat, to: .home)
            fixedRow(ShellWords.search, icon: .search, row: .search, to: .search)
        } places: {
            ForEach(state.places, id: \.self) { place in
                fixedRow(
                    ShellWords.place(place), icon: place.icon, row: .place(place), to: place.route,
                    mark: placeMark(place))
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
                icon: .folder, level: .chat, isHere: state.here == .folder(folder.id),
                mark: folder.asking ? askingMark : .none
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

    /// A chat's row, with "Rename" and "Delete" in its menu, or the field the
    /// chat is renamed in.
    @ViewBuilder private func chatRow(_ chat: SideChat, level: SideItemLevel) -> some View {
        let isHere = state.here == .chat(chat.id)
        if context.managesChats {
            if let rename = context.rename(inRowOf: chat.id, pageIsOpen: isHere) {
                ChatRenameField(
                    rename: rename, style: isHere ? .body.semibold : .body,
                    context: context
                )
                .sideItemField(level: level)
                .sideMenuRow(SideRow.chat(chat.id))
            } else {
                chatItem(chat, level: level)
                    .rowMenu(ChatWords.more, inset: Space.related) {
                        Button(ChatsInOrderWords.rename.text) {
                            context.beginRenaming(chat.id, in: .row)
                        }
                        DeleteEntry { context.askToDelete(chat: chat.id) }
                    }
                    .sideMenuRow(SideRow.chat(chat.id))
            }
        } else {
            chatItem(chat, level: level).sideMenuRow(SideRow.chat(chat.id))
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
        _ words: AppWords, icon: Icon, row: SideRow, to route: Route, mark: SideMark = .none
    ) -> some View {
        SideItem(words, icon: icon, isHere: state.here == row, mark: mark) {
            navigation.openTop(route)
        }
        .disabled(state.closed.contains(row))
    }

    private func placeMark(_ place: SidePlace) -> SideMark {
        guard place == .activity, state.needsYou > 0 else { return .none }
        let count = AppWords(state.needsYou)
        return state.live ? .count(count) : .savedCount(count)
    }

    /// The dot of something asking, with what VoiceOver says for it.
    private var askingMark: SideMark {
        state.live ? .asking(ShellWords.isAsking) : .wasAsking(ShellWords.wasAsking)
    }
}

/// A chat's name in its row: the name the owner gave it, its first words, or
/// the app's own words when it has neither.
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

extension LampTone {
    /// The tone of the line under the app's name.
    var brand: BrandTone {
        switch self {
        case .quiet: .quiet
        case .second: .kept
        case .amber: .needs
        case .failure: .down
        }
    }
}

extension SidePlace {
    /// The place's icon.
    fileprivate var icon: Icon {
        switch self {
        case .activity: .activity
        case .dashboard: .dashboard
        case .jobs: .clock
        case .memory: .memory
        case .skills: .book
        case .connections: .link
        case .developer: .code
        }
    }

    /// The top route the place opens.
    var route: Route {
        switch self {
        case .activity: .activity
        case .dashboard: .dashboard(.jobs)
        case .jobs: .jobs
        case .memory: .memory
        case .skills: .skills
        case .connections: .connections
        case .developer: .developer
        }
    }
}
