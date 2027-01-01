// A folder's own page: its name as the title and its menu at the right, then
// what its chats wait for, the chats themselves, newest first, the artifacts
// made in them and the facts that came from them. The chats are those the shell
// already reads to the end for the side menu; the artifacts and the facts are
// read here. "Rename" in the menu turns the title into a field, saved with
// Return and dropped with Escape. "Rename" in the menu of the folder's row
// opens the page like that. "Delete folder" asks first, and deletes only
// the folder: its chats go back to the list and the page goes home.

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
            } content: {
                VStack(alignment: .leading, spacing: Space.parts) {
                    if !page.openNow.isEmpty {
                        openNow(page.openNow)
                    }
                    chats(page)
                    if context.source.store.facts?.offers("artifacts") == true {
                        FolderArtifacts(folder: folder, context: context)
                    }
                    if context.source.store.facts?.offers("memory") == true {
                        FolderFacts(folder: folder, context: context)
                    }
                }
            }
            .overlayPreferenceValue(FolderMenuPlace.self, alignment: .topLeading) { dots in
                openMenu(page, under: dots)
            }
            .onChange(of: context.chatsInOrder.folderToRename, initial: true) { _, asked in
                guard asked == folder else { return }
                context.chatsInOrder.folderToRename = nil
                edits.beginRename(from: page.savedName)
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

    /// The menu's dots, with the menu under them while it is open. The reader
    /// takes no act, so it has none.
    @ViewBuilder private func actions(_ page: FolderState) -> some View {
        if edits.rename != nil {
            IconButton(.more, ChatsInOrderWords.moreAboutFolder) { menuOpen.toggle() }
                .anchorPreference(key: FolderMenuPlace.self, value: .bounds) { $0 }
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
                        FolderRow {
                            context.navigation.open(.chat(chat.id))
                        } name: {
                            ChatsInOrderChatName(name: chat.name, role: .folderRow)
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

/// The artifacts made in the folder's chats, each opening beside its chat. A
/// folder with none has no heading for them.
private struct FolderArtifacts: View {
    let folder: FolderId
    let context: ScreenContext

    var body: some View {
        let loader = context.source.loader
        let params = ArtifactListParams(folder: folder)
        let read = folderArtifacts(loader.state(Calls.artifactList, params))
        // A stack holds the read, since one still on its way is no view.
        VStack(alignment: .leading, spacing: Space.blocks) {
            SkillsShown(
                read: read,
                tryAgain: { Task { await loader.tryAgain(Calls.artifactList, params) } }
            ) { rows in
                if !rows.isEmpty {
                    Phrase(ChatsInOrderWords.folderArtifacts, .partHead)
                    RowList {
                        ForEach(rows, id: \.opens) { row in
                            FolderRow {
                                context.navigation.open(row.opens)
                            } name: {
                                Text(
                                    MarkedTextView.leadingOutside(
                                        RecordTextView.drawn(row.title),
                                        source: row.isOutside ? .outside : .model,
                                        outsideLabel: ShellWords.fromOutside)
                                ).role(.folderRow)
                            }
                        }
                    }
                    .rowsOnWhiteSheet()
                }
            }
        }
        .holdingRead(Calls.artifactList, params, in: loader)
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

/// One fact.
private struct FolderFactRow: View {
    let row: MemoryRow
    let context: ScreenContext

    var body: some View {
        FolderRow {
            context.navigation.open(.memoryFact(row.id))
        } name: {
            MarkedTextView(inRow: row.text, role: .memoryFact, outsideLabel: ShellWords.fromOutside)
        }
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

/// A row of the folder's page. A press opens what it names.
private struct FolderRow<Name: View>: View {
    let open: () -> Void
    @ViewBuilder let name: Name

    var body: some View {
        Button(action: open) {
            name.frame(maxWidth: .infinity, alignment: .leading).contentShape(Rectangle())
        }
        .buttonStyle(.press(.row))
    }
}

extension TextRole {
    /// The name of a chat or an artifact on a folder's page.
    fileprivate static let folderRow = TextRole(.body, Palette.ink)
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
