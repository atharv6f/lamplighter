// The side panel this area opens beside a chat, from "Export this chat" in the
// chat's menu. Its field "Export to" is sent as typed, with a leading ~ made
// into the owner's home folder.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The panel beside the chat, when the chat's menu opened it.
struct ChatsInOrderPanelView: View {
    let context: ScreenContext
    @Environment(\.chatPart) private var part

    /// The part's view line.
    static let line = PartViewLine(line: ChatsInOrderRoutes.chatPanel) { context in
        AnyView(ChatsInOrderPanelView(context: context))
    }

    var body: some View {
        let window = ChatsInOrderWindow.of(context.navigation, local: context.local)
        if let part, window.exporting == part.session {
            ChatExportPanel(session: part.session, context: context) { window.exporting = nil }
                .id(ObjectIdentifier(context.source))
        }
    }
}

/// "Export this chat": the folder, then "Export", then where it went.
private struct ChatExportPanel: View {
    let context: ScreenContext
    let close: () -> Void
    @State private var export: ChatExport

    init(session: SessionId, context: ScreenContext, close: @escaping () -> Void) {
        self.context = context
        self.close = close
        _export = State(
            initialValue: ChatExport(session, home: context.homeFolder, acts: context.acts))
    }

    var body: some View {
        SidePanel(
            ChatsInOrderWords.exportThisChat, closeWords: ChatsInOrderWords.closePanel,
            closeTip: ChatsInOrderWords.closePanelTip,
            close: leave
        ) {
            ChatExportField(ChatsInOrderWords.exportTo, folder: $export.folder)
            Button(ChatsInOrderWords.export.text) { Task { await export.export() } }
                .buttonStyle(.canvas(.ink))
                .disabled(!export.canExport)
            if let written = export.written {
                LabelledPart(ChatsInOrderWords.exportedTo) {
                    Text(verbatim: written).textStyle(.code)
                        .foregroundStyle(Palette.ink2)
                        .textSelection(.enabled)
                }
            }
            if let control = export.control {
                ChatsInOrderActAfter(control: control, zone: context.zone) {
                    await export.export()
                }
            }
        }
    }

    private func leave() {
        export.control?.leave()
        close()
    }
}

/// The field for the folder a chat's export is written in, in the mono
/// typeface, under the words given.
struct ChatExportField: View {
    let label: AppWords
    @Binding var folder: String

    init(_ label: AppWords, folder: Binding<String>) {
        self.label = label
        _folder = folder
    }

    var body: some View {
        LabelledPart(label) {
            TextField(text: $folder) {
                Text(verbatim: ChatsInOrderWords.exportFolder.text)
            }
            .labelsHidden()
            .monoFieldLook()
            .accessibilityLabel(Text(verbatim: ChatsInOrderWords.exportFolder.text))
        }
    }
}

extension TextRole {
    /// The words of a panel, a bar or a sheet this area draws.
    static let panelText = TextRole(.body, Palette.ink2)
}
