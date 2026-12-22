// Making a folder from the side menu: a small folder mark at the right of the
// "Chats" heading turns naming on, and a field among the folders, where the
// new one will sit, takes its name. Return sends it, and the field closes
// once the service made the folder; Escape closes it with nothing sent. Nothing else is asked. The two
// parts share whether naming is on through the window's state.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The mark beside the side menu's "Chats" heading. Not drawn on the
/// reader, which takes no act.
struct FolderNewMark: View {
    let context: ScreenContext

    /// The part's view line.
    static let line = PartViewLine(line: ChatsInOrderRoutes.parts[0]) { context in
        AnyView(FolderNewMark(context: context))
    }

    var body: some View {
        if context.acts != nil {
            IconButton(
                .folderPlus, ChatsInOrderWords.newFolder, tip: ChatsInOrderWords.newFolderTip,
                size: .small
            ) {
                ChatsInOrderWindow.of(context.navigation, local: context.local)
                    .namingFolder = true
            }
        }
    }
}

/// The field among the folders while a new folder is named, with the lines
/// after its act when the service did not make it.
struct FolderNewField: View {
    let context: ScreenContext
    @State private var naming: FolderNaming

    /// The part's view line. A new source gets a field of its own, since its
    /// act runner is another.
    static let line = PartViewLine(line: ChatsInOrderRoutes.parts[1]) { context in
        AnyView(FolderNewField(context: context).id(ObjectIdentifier(context.source)))
    }

    init(context: ScreenContext) {
        self.context = context
        _naming = State(initialValue: FolderNaming(acts: context.acts))
    }

    var body: some View {
        let window = ChatsInOrderWindow.of(context.navigation, local: context.local)
        if window.namingFolder, let control = naming.control {
            VStack(alignment: .leading, spacing: Space.inControl) {
                NamingField(
                    $naming.name, icon: .folder, label: ChatsInOrderWords.newFolderName,
                    hint: ChatsInOrderWords.namingHint,
                    onSave: { Task { await naming.save() } },
                    onCancel: {
                        naming.close()
                        window.namingFolder = false
                    })
                if let after = actAfter(
                    control.state, canTryAgain: control.canTryAgain,
                    proofNotPossible: control.proofNotPossible)
                {
                    // A name that did not go stays in the field, so Return
                    // presses again; only a lost answer offers more.
                    ActAfterLines(after, drawing: [.tryAgain, .seeWhatWasSaved]) { offer in
                        switch offer {
                        case .tryAgain: Task { await control.tryAgain() }
                        case .seeWhatWasSaved: control.seeWhatWasSaved()
                        case .pressAgain, .openWorkingChat: break
                        }
                    }
                    .padding(.horizontal, Space.blocks)
                }
            }
            // Made: at once, or late after the act went again by itself.
            .onChange(of: naming.made) { _, made in
                guard made else { return }
                naming.close()
                window.namingFolder = false
            }
        }
    }
}
