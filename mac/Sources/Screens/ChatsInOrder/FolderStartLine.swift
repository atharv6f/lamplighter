// On the home page, after "New chat" on a folder's page: a line under the
// greeting that says the chat goes in the folder, with "Start it outside the folder" to
// start a plain chat instead. It hands the home page's start the work of
// filing the chat once the service saved it. Leaving the home page forgets
// the folder, so a later home page starts plain.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The line that says the home page's next chat goes in a folder.
struct FolderStartLine: View {
    let context: ScreenContext
    @Environment(\.homeStartState) private var start

    /// The part's view line.
    static let line = PartViewLine(line: ChatsInOrderRoutes.parts[2]) { context in
        AnyView(FolderStartLine(context: context))
    }

    var body: some View {
        let window = ChatsInOrderWindow.of(context.navigation, local: context.local)
        if let start, let id = window.newChatIn,
            let folder = context.source.store.folders[id]
        {
            FlowRow(spacing: Space.related) {
                Phrase(ChatsInOrderWords.newChatGoesIn, .lead)
                RecordTextView(RecordText(folder.name), role: .lead)
                TextLink(ChatsInOrderWords.startOutsideFolder) {
                    folderDropNewChat(start, window: window)
                }
            }
            // The home page makes a new start on every move, so the work is
            // handed to the one shown.
            .task(id: ObjectIdentifier(start)) {
                folderFileOnceStarted(start, in: id, acts: context.acts, window: window)
            }
            .onDisappear { window.newChatIn = nil }
        }
    }
}
