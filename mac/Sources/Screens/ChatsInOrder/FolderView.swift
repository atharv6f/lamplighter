// A folder's own page: its name as the title, its menu and "New chat" at the
// right, then what its chats wait for, the chats themselves, newest first, and
// the facts that came from them. The chats are those the shell already reads
// to the end for the side menu; the facts are read here. "Rename" in
// the menu turns the title into a field, saved with Return and dropped with
// Escape. "Delete folder" asks first, and deletes only the folder: its chats
// go back to the list and the page goes home.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// A folder's page.
struct FolderView: View {
    let context: ScreenContext
    let folder: FolderId
    @State private var edits: FolderEdits
    @State private var menuOpen: Bool

    /// The route's view line. A new source gets a page of its own, since its
    /// act runner is another.
    static let line = ViewLine(route: .folder) { route, _, context in
        guard case .folder(let folder) = route else { return AnyView(EmptyView()) }
        return AnyView(
            FolderView(context: context, folder: folder)
                .id(FolderPageKey(folder: folder, source: ObjectIdentifier(context.source))))
    }

    init(context: ScreenContext, folder: FolderId) {
        self.context = context
        self.folder = folder
        // Made here so the first frame already has its acts. SwiftUI keeps
        // the first one; one made by a redraw is dropped.
        let edits = FolderEdits(folder, acts: context.acts)
        // A picture of the rename seeds its field with the folder's name.
        if context.local["folders.renaming"] == .bool(true),
            let page = folderState(
                folder, store: context.source.store, now: context.now(), zone: context.zone)
        {
            edits.beginRename(from: page.savedName)
        }
        _edits = State(initialValue: edits)
        _menuOpen = State(initialValue: context.local["folders.menu_open"] == .bool(true))
    }

    var body: some View {
        if let page = folderState(
            folder, store: context.source.store, now: context.now(), zone: context.zone)
        {
            PlacePage {
                title(page)
            } action: {
                actions(page)
            } lead: {
                EmptyView()
            } content: {
                VStack(alignment: .leading, spacing: Space.parts) {
                    if !page.openNow.isEmpty {
                        openNow(page.openNow)
                    }
                    chats(page)
                    if context.source.store.facts?.offers("memory") == true {
                        FolderFacts(folder: folder, context: context)
                    }
                }
            }
            .overlayPreferenceValue(FolderMenuPlace.self, alignment: .topLeading) { dots in
                openMenu(page, under: dots)
            }
            .onDisappear { edits.rename?.leave() }
        } else {
            // Deleted from another app, or from the phone. Until the store
            // has caught up it may simply not hold the folders yet.
            PlainPage {
                if context.source.store.caughtUp {
                    Phrase(ChatsInOrderWords.folderGone, .lead)
                }
            }
        }
    }

    /// The name, or the field it is renamed in.
    @ViewBuilder private func title(_ page: FolderState) -> some View {
        if edits.renaming != nil {
            FolderNameField(name: $edits.renaming.typedName) {
                Task { await edits.saveRename(over: page.savedName) }
            } cancel: {
                edits.cancelRename()
            }
        } else {
            RecordTextView(page.name, role: .pageTitle)
        }
    }

    /// The menu's dots, with the menu under them while it is open, then "New
    /// chat". The reader takes no act, so it has neither.
    @ViewBuilder private func actions(_ page: FolderState) -> some View {
        if edits.rename != nil {
            HStack(spacing: Space.related) {
                IconButton(.more, ChatsInOrderWords.moreAboutFolder) { menuOpen.toggle() }
                    .anchorPreference(key: FolderMenuPlace.self, value: .bounds) { $0 }
                Button {
                    // The home page's next chat is filed here once it starts.
                    ChatsInOrderWindow.of(context.navigation, local: context.local)
                        .newChatIn = folder
                    context.navigation.openTop(.home)
                } label: {
                    Text(verbatim: ShellWords.newChat.text)
                }
                .buttonStyle(.canvas(.line, height: .regular))
            }
        }
    }

    /// The open menu, over the whole page, its right edge under the dots'
    /// right edge. Drawn over the page rather than beside the dots, so the
    /// lead line and the list under it cannot cover it.
    @ViewBuilder private func openMenu(_ page: FolderState, under dots: Anchor<CGRect>?)
        -> some View
    {
        if menuOpen, let dots {
            GeometryReader { proxy in
                let place = proxy[dots]
                ZStack(alignment: .topLeading) {
                    Color.clear.allowsHitTesting(false)
                    menu(page)
                        .alignmentGuide(.leading) { $0[.trailing] - place.maxX }
                        .alignmentGuide(.top) { _ in -(place.maxY + 4) }
                }
            }
        }
    }

    private func menu(_ page: FolderState) -> some View {
        PageMenu(close: { menuOpen = false }) {
            MenuEntry(ChatsInOrderWords.rename) {
                menuOpen = false
                edits.beginRename(from: page.savedName)
            }
            MenuEntry(ChatsInOrderWords.deleteFolder) {
                menuOpen = false
                context.askToDelete(folder: folder)
            }
        }
        .fixedSize()
    }

    @ViewBuilder private func chats(_ page: FolderState) -> some View {
        if page.chats.isEmpty {
            Phrase(ChatsInOrderWords.noChatsYet, .note)
        } else {
            VStack(alignment: .leading, spacing: Space.blocks) {
                Phrase(ChatsInOrderWords.folderChats, .partHead)
                RowList {
                    ForEach(page.chats, id: \.id) { chat in
                        FolderChatRow(chat: chat) {
                            context.navigation.open(.chat(chat.id))
                        }
                        .deletable(context.canDelete(by: Calls.sessionDelete)) {
                            context.askToDelete(chat: chat.id)
                        }
                    }
                }
                .rowsOnWhiteSheet()
            }
        }
    }

    /// What the folder's chats need. Each is answered in its chat, where what
    /// led to it is in view.
    private func openNow(_ rows: [NeedsYouRow]) -> some View {
        VStack(alignment: .leading, spacing: Space.blocks) {
            Phrase(ChatsInOrderWords.openNow, .partHead)
            RowList {
                ForEach(rows, id: \.place) { row in
                    Button {
                        context.navigation.open(row.place.page)
                    } label: {
                        ListRow {
                            ChatsInOrderChatName(name: row.name, role: .itemTitle)
                        } detail: {
                            NeedsYouTextView(text: row.need, role: .itemDetail, inRow: true)
                        } mark: {
                            Dot(.needs)
                        } trailing: {
                            Chevron()
                        }
                        .contentShape(Rectangle())
                    }
                    .buttonStyle(.press(.row))
                }
            }
            .rowsOnWhiteSheet()
        }
    }
}

/// The facts that came from the folder's chats, each opening its page. A
/// folder with none has no heading for them.
private struct FolderFacts: View {
    let folder: FolderId
    let context: ScreenContext

    var body: some View {
        let loader = context.source.loader
        let read = folderFacts(
            loader.list(Calls.memoryList, MemoryPage.list), in: folder,
            store: context.source.store, now: context.now(), zone: context.zone)
        // A stack holds the read, since a list still loading is no view.
        VStack(alignment: .leading, spacing: Space.blocks) {
            SkillsShown(
                read: read,
                tryAgain: { Task { await loader.tryAgain(Calls.memoryList, MemoryPage.list) } }
            ) { rows in
                if !rows.isEmpty {
                    Phrase(ChatsInOrderWords.folderFacts, .partHead)
                    RowList {
                        ForEach(rows) { FolderFactRow(row: $0, context: context) }
                    }
                    .rowsOnWhiteSheet()
                }
            }
        }
        // Every page of it: a fact of this folder may be on any of them.
        .holdingWholeList(Calls.memoryList, MemoryPage.list, in: loader)
    }
}

/// One fact and the day it was made.
private struct FolderFactRow: View {
    let row: MemoryRow
    let context: ScreenContext

    var body: some View {
        Button {
            context.navigation.open(.memoryFact(row.id))
        } label: {
            HStack(alignment: .firstTextBaseline, spacing: Space.inCard) {
                MarkedTextView(
                    inRow: row.text, role: .memoryFact, outsideLabel: ShellWords.fromOutside
                )
                .frame(maxWidth: .infinity, alignment: .leading)
                Phrase(row.day, .memoryDay).givesWayToRowDots()
            }
            .contentShape(Rectangle())
        }
        .buttonStyle(.press(.row))
        .deletable(context.canDelete(by: Calls.memoryForget)) {
            context.askToDelete(fact: row.id, saying: row.text)
        }
    }
}

/// Where the folder's menu control is, so the open menu can stand under it.
private struct FolderMenuPlace: PreferenceKey {
    static var defaultValue: Anchor<CGRect>? { nil }

    static func reduce(value: inout Anchor<CGRect>?, nextValue: () -> Anchor<CGRect>?) {
        value = value ?? nextValue()
    }
}

/// What tells two folder pages apart: the folder, and the source whose act
/// runner the page's acts use.
private struct FolderPageKey: Hashable {
    let folder: FolderId
    let source: ObjectIdentifier
}

/// A chat filed in the folder: its name, its day and what else is said of
/// it, and the chevron.
private struct FolderChatRow: View {
    let chat: FolderChat
    let open: () -> Void

    var body: some View {
        Button(action: open) {
            // Not a ListRow, which puts the chevron beside the first line: here
            // the whole row is pressed, so it stands in the row's middle.
            HStack(spacing: Space.inCard) {
                VStack(alignment: .leading, spacing: Space.inControl) {
                    ChatsInOrderChatName(name: chat.name, role: .itemTitle)
                    Phrase(chat.line, .itemDetail)
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                Chevron().givesWayToRowDots()
            }
            .contentShape(Rectangle())
        }
        .buttonStyle(.press(.row))
    }
}

/// The title as a field while the folder is renamed: Return saves, Escape
/// drops the new name. It is drawn as a field, with the line that says so
/// under it: a plain field in the title's own type looked like the title,
/// so a rename seemed to do nothing.
private struct FolderNameField: View {
    @Binding var name: String
    let save: () -> Void
    let cancel: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: Space.inControl) {
            TextField(text: $name) {
                Text(verbatim: ChatsInOrderWords.folderName.text)
            }
            .labelsHidden()
            .fieldLook()
            .frame(width: 400)
            .accessibilityLabel(Text(verbatim: ChatsInOrderWords.folderName.text))
            .onSubmit(save)
            .onExitCommand(perform: cancel)
            Phrase(ChatsInOrderWords.namingHint, .menuHint)
        }
        // The menu the rename was chosen from held the keyboard; the field
        // takes it as it opens.
        .takesTheKeysAsItOpens()
    }
}
