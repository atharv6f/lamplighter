// Beside a chat's name: "In the folder", then the folder's name, which opens
// the folder's page where the gate opens it.

import Core
import Design
import SwiftUI

/// The folder a chat is in, in its head.
struct ChatFolderNoteView: View {
    let context: ScreenContext
    @Environment(\.chatPart) private var part
    @Environment(\.ground) private var ground

    /// The part's view line.
    static let line = PartViewLine(line: ChatsInOrderRoutes.chatFolderNote) { context in
        AnyView(ChatFolderNoteView(context: context))
    }

    var body: some View {
        if let session = part.flatMap({ context.source.store.sessions[$0.session] }),
            let note = chatFolderNote(session, store: context.source.store)
        {
            HStack(spacing: Space.inControl) {
                Phrase(ChatsInOrderWords.inFolder, TextRole.note.on(ground))
                if context.opens(.folder(note.folder)) {
                    Button {
                        context.navigation.open(.folder(note.folder))
                    } label: {
                        RecordTextView(note.name, role: TextRole.note.on(ground)).underline()
                    }
                    .buttonStyle(.press(.link))
                    .accessibilityAddTraits(.isLink)
                } else {
                    RecordTextView(note.name, role: TextRole.note.on(ground))
                }
            }
        }
    }
}
