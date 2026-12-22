// The page of one copy's change: each changed path with its counts and its
// marks, the change itself, and "Discard this copy" once the owner has
// typed the copy's name again.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The page of one copy's change.
struct CopyChangesScreen: View {
    let context: ScreenContext
    @State private var discard: CopyDiscard

    init(copy: WorkspaceId, context: ScreenContext) {
        self.context = context
        _discard = State(initialValue: CopyDiscard(copy: copy, acts: context.acts))
    }

    var body: some View {
        let loader = context.source.loader
        let params = CopyChangesParams(workspace: discard.copy)
        PlacePage {
            MemoryLineText(
                [
                    .record(RecordText(discard.copy.rawValue)),
                    .words(ConnectionsWords.theChange),
                ],
                role: .pageTitle)
        } back: {
            BackLink(ConnectionsWords.copiesTitle) { context.navigation.back() }
        } lead: {
            Phrase(ConnectionsWords.changeLead, .lead)
        } content: {
            switch copyChangesState(loader.state(Calls.copyChanges, params)) {
            case .loading:
                Phrase(MemoryWords.loading, .note)
            case .failed:
                MemoryReadFailed { Task { await loader.tryAgain(Calls.copyChanges, params) } }
            case .change(let change):
                CopyChangeView(change: change, discard: discard, context: context)
            }
        }
        .holdingRead(Calls.copyChanges, params, in: loader)
        .onChange(of: discard.discard?.state) { _, state in
            if state == .done { context.navigation.back() }
        }
        .onDisappear { discard.discard?.leave() }
    }
}

/// The change: its paths, its text, and the discard under them.
private struct CopyChangeView: View {
    let change: CopyChange
    let discard: CopyDiscard
    let context: ScreenContext

    var body: some View {
        if let problem = change.problem {
            MarkedTextView(problem, role: .note, outsideLabel: ConnectionsWords.serviceSays)
        }
        if !change.files.isEmpty {
            SettingsGroup {
                ForEach(change.files) { file in
                    SettingsRow {
                        RecordTextView(file.path, role: .itemTitle)
                    } detail: {
                        if !file.marks.isEmpty {
                            Phrase(AppWords.joined(file.marks, separator: ", "), .itemDetail)
                        }
                    } control: {
                        Phrase(file.counts, .exact)
                    }
                }
            }
        }
        CopyChangeText(text: change.text)
        CopyDiscardForm(change: change, discard: discard, context: context)
    }
}

/// "Discard this copy", the field its name is typed in again, and what the
/// discard did.
private struct CopyDiscardForm: View {
    let change: CopyChange
    @Bindable var discard: CopyDiscard
    let context: ScreenContext

    var body: some View {
        VStack(alignment: .leading, spacing: Space.blocks) {
            Phrase(ConnectionsWords.discardLine, .note)
            HStack(spacing: Space.blocks) {
                TextField(
                    text: $discard.typed,
                    prompt: Text(verbatim: "")
                ) {
                    Text(verbatim: ConnectionsWords.copysName.text)
                }
                .monoFieldLook()
                .emptyWords(ConnectionsWords.copysName, isEmpty: discard.typed.isEmpty)
                .frame(width: 320)
                MemoryActButton(
                    ConnectionsWords.discardThisCopy,
                    maySend: context.memoryMaySend(Calls.copyDiscard),
                    state: discard.discard?.state
                ) { Task { await discard.discardIt(change) } }
                .disabled(!discard.nameMatches)
            }
            MemoryAfter(control: discard.discard, zone: context.zone)
        }
    }
}

/// The change line by line in the one diff look, in a code box; inside the
/// box for outside text when it came from outside, as every marked text is.
private struct CopyChangeText: View {
    let text: MarkedText

    var body: some View {
        if MarkedTextView.isOwnersOrAgents(text.source) {
            lines
        } else {
            OutsideBox(from: ConnectionsWords.theChangeLabel) { lines }
        }
    }

    private var lines: some View {
        CodeBox { DiffLinesView(change: text) }
    }
}
