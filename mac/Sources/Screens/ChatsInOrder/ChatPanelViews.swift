// The side panel this area opens beside a chat, from the chat's menu:
// "Export this chat" and "Delete this chat". Each holds the field "Export
// to", sent as typed with a leading ~ made into the owner's home folder.
// Deleting carries the chat's newest place, which no record gives yet, so on
// a live service its control is drawn off with words that say so. Closing
// the panel, or a chat deleted, takes it away.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The panel beside the chat, when the chat's menu opened one.
struct ChatsInOrderPanelView: View {
    let context: ScreenContext
    @Environment(\.chatPart) private var part

    /// The part's view line.
    static let line = PartViewLine(line: ChatsInOrderRoutes.chatPanel) { context in
        AnyView(ChatsInOrderPanelView(context: context))
    }

    var body: some View {
        let window = ChatsInOrderWindow.of(context.navigation, local: context.local)
        if let part, let panel = window.chatPanel, panel.session == part.session {
            let close = { window.chatPanel = nil }
            Group {
                switch panel {
                case .export(let session):
                    ChatExportPanel(session: session, context: context, close: close)
                case .delete(let session):
                    ChatDeletePanel(session: session, context: context, close: close)
                }
            }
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
            close: leave
        ) {
            ChatsInOrderExportField(folder: $export.folder)
            Button(ChatsInOrderWords.export.text) { Task { await export.export() } }
                .buttonStyle(.canvas(.ink))
                .disabled(!export.canExport)
            if let written = export.written {
                LabelledPart(ChatsInOrderWords.exportedTo) {
                    Text(verbatim: written).textStyle(.mono(.size13, line: .line20))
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

/// "Delete this chat": what it does, the folder, what goes and what stays,
/// then "Export, then delete" and "Keep the chat".
private struct ChatDeletePanel: View {
    let context: ScreenContext
    let close: () -> Void
    @State private var delete: ChatDelete

    init(session: SessionId, context: ScreenContext, close: @escaping () -> Void) {
        self.context = context
        self.close = close
        // No record gives the chat's newest place yet: see `ChatDelete`.
        _delete = State(
            initialValue: ChatDelete(
                session, newest: nil, home: context.homeFolder, acts: context.acts))
    }

    var body: some View {
        SidePanel(
            ChatsInOrderWords.deleteThisChat, closeWords: ChatsInOrderWords.closePanel,
            close: leave
        ) {
            Phrase(ChatsInOrderWords.deleteLead, .panelText)
            ChatsInOrderExportField(folder: $delete.folder)
            LabelledPart(ChatsInOrderWords.whatGoes) {
                Phrase(ChatsInOrderWords.whatGoesLine, .panelText)
            }
            LabelledPart(ChatsInOrderWords.whatStays) {
                Phrase(ChatsInOrderWords.whatStaysLine, .panelText)
            }
            VStack(spacing: 8) {
                Button {
                    Task { await delete.delete() }
                } label: {
                    Text(verbatim: ChatsInOrderWords.exportThenDelete.text)
                        .frame(maxWidth: .infinity)
                }
                .buttonStyle(.canvas(.ink))
                .disabled(!delete.canDelete)
                Button(action: leave) {
                    Text(verbatim: ChatsInOrderWords.keepTheChat.text)
                        .frame(maxWidth: .infinity)
                }
                .buttonStyle(.canvas(.line))
            }
            if let notYet = delete.notYet {
                Phrase(notYet, .note)
            }
            if let control = delete.control {
                ChatsInOrderActAfter(control: control, zone: context.zone) {
                    await delete.delete()
                }
            }
        }
    }

    private func leave() {
        delete.control?.leave()
        close()
    }
}

/// The field "Export to": a folder on this Mac, in the mono typeface, as
/// the canvas draws it.
private struct ChatsInOrderExportField: View {
    @Binding var folder: String

    var body: some View {
        LabelledPart(ChatsInOrderWords.exportTo) {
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
    /// The words of a side panel this area opens.
    static let panelText = TextRole(.ui(.size14, line: .line22), Palette.ink2)
}
