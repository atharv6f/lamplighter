// What one chat changed in a repository: the chat's name, "Open the chat" and
// "Continue in a new chat" with that chat's first message typed in place, each
// changed file, the change itself, and "Delete these changes", which asks for
// the copy's name.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The page of one copy's change.
struct CopyChangesScreen: View {
    let context: ScreenContext
    @State private var acts: CopyActs

    init(copy: WorkspaceId, context: ScreenContext) {
        self.context = context
        let acts = CopyActs(
            carryOn: CopyContinue(copy: copy, acts: context.acts),
            discard: CopyDiscard(copy: copy, acts: context.acts))
        // Pictures of the page open the message box, or ask for the name.
        if context.local["copies.continuing"] == .bool(true) {
            acts.carryOn.open(onlyPrivate: false)
        }
        if context.local["copies.deleting"] == .bool(true) { acts.discard.ask() }
        _acts = State(initialValue: acts)
    }

    var body: some View {
        let loader = context.source.loader
        let params = CopyChangesParams(workspace: acts.discard.copy)
        let read = copyChangesState(loader.state(Calls.copyChanges, params))
        PlacePage {
            MemoryLineText([title(read)], role: .pageTitle)
        } back: {
            BackLink(ConnectionsWords.back) { context.navigation.back() }
        } content: {
            VStack(alignment: .leading, spacing: Space.parts) {
                switch read {
                case .loading:
                    Phrase(MemoryWords.loading, .note)
                case .failed:
                    MemoryReadFailed { Task { await loader.tryAgain(Calls.copyChanges, params) } }
                case .change(let change):
                    CopyChangeView(change: change, acts: acts, context: context)
                }
            }
        }
        .holdingRead(Calls.copyChanges, params, in: loader)
        .background {
            Color.clear.holdingRead(Calls.copyList, CopyListParams(), in: loader)
        }
        .onChange(of: acts.discard.discard?.state) { _, state in
            if state == .done { context.navigation.back() }
        }
        .onChange(of: acts.carryOn.carryOn?.state) { _, state in
            // The new chat opens once its first message is saved.
            if state == .done, let session = acts.carryOn.carryOn?.result?.session.id {
                context.navigation.open(.chat(session))
            }
        }
        .onDisappear {
            acts.discard.discard?.leave()
            acts.carryOn.carryOn?.leave()
        }
    }

    private func title(_ read: CopyChangesState) -> MemoryPiece {
        guard case .change(let change) = read else { return .words(ConnectionsWords.changes) }
        return copyTitle(change.copy, context.source.store.sessions)
    }
}

/// The page's two presses.
private struct CopyActs {
    let carryOn: CopyContinue
    let discard: CopyDiscard
}

/// The change: what the owner may do with it, its files, its text, and the
/// delete under them.
private struct CopyChangeView: View {
    let change: CopyChange
    let acts: CopyActs
    let context: ScreenContext

    var body: some View {
        let loader = context.source.loader
        let use = copyUse(change.copy.id, loader.state(Calls.copyList, CopyListParams()))
        CopyUseView(use: use, change: change, carryOn: acts.carryOn, context: context)
        if let problem = change.problem {
            MarkedTextView(problem, role: .note, outsideLabel: ConnectionsWords.serviceSays)
        }
        if !change.files.isEmpty {
            LabelledPart(ConnectionsWords.filesChanged(change.files.count)) { files }
        }
        CopyChangeText(text: change.text)
        if use.mayDelete {
            CopyDeletePart(change: change, discard: acts.discard, context: context)
        }
    }

    private var files: some View {
        LinedCard {
            ForEach(change.files) { file in
                TileRow {
                    Tile(.page)
                } title: {
                    RecordTextView(file.path, role: .itemTitle)
                } detail: {
                    if !file.marks.isEmpty {
                        Phrase(AppWords.joined(file.marks, separator: ", "), .itemDetail)
                    }
                } trailing: {
                    Phrase(file.counts, .exact)
                }
            }
        }
    }
}

/// "Open the chat" and "Continue in a new chat", or why the change can't be
/// carried on.
private struct CopyUseView: View {
    let use: CopyUse
    let change: CopyChange
    let carryOn: CopyContinue
    let context: ScreenContext

    var body: some View {
        VStack(alignment: .leading, spacing: Space.blocks) {
            switch use {
            case .held(let why):
                Phrase(why, .note)
            case .failed:
                MemoryReadFailed {
                    let loader = context.source.loader
                    Task { await loader.tryAgain(Calls.copyList, CopyListParams()) }
                }
            case .loading, .review, .free:
                EmptyView()
            }
            HStack(spacing: Space.related) {
                if let chat = copyChat(change.copy, context.source.store.sessions) {
                    Button {
                        context.navigation.open(.chat(chat.id))
                    } label: {
                        Text(verbatim: ConnectionsWords.openChat.text)
                    }
                    .buttonStyle(.canvas(.line))
                }
                if case .free(let onlyPrivate) = use, !carryOn.isOpen {
                    MemoryActButton(
                        ConnectionsWords.continueInNewChat, kind: .ink,
                        maySend: context.memoryMaySend(Calls.codeCarryOn), state: nil
                    ) { carryOn.open(onlyPrivate: onlyPrivate) }
                }
            }
            if case .free(let onlyPrivate) = use, carryOn.isOpen {
                CopyContinueBox(acts: carryOn, onlyPrivate: onlyPrivate, zone: context.zone)
            }
        }
    }
}

/// The first message of the chat that carries the change on, whether that
/// chat is private, and "Send" and "Cancel".
private struct CopyContinueBox: View {
    @Bindable var acts: CopyContinue
    let onlyPrivate: Bool
    let zone: DrawingZone

    var body: some View {
        VStack(alignment: .leading, spacing: Space.blocks) {
            TextField(text: $acts.text, prompt: Text(verbatim: "")) {
                Text(verbatim: ConnectionsWords.firstMessage.text)
            }
            .fieldLook()
            .emptyWords(ConnectionsWords.firstMessage, isEmpty: acts.text.isEmpty)
            .accessibilityLabel(Text(verbatim: ConnectionsWords.firstMessage.text))
            HStack(spacing: Space.blocks) {
                // The switch draws no label of its own, so the words sit
                // beside it.
                Toggle(isOn: $acts.isPrivate) {
                    Text(verbatim: ConnectionsWords.privateChat.text)
                }
                .toggleStyle(.canvasSwitch)
                .disabled(onlyPrivate)
                Phrase(
                    onlyPrivate ? ConnectionsWords.privateOnly : ConnectionsWords.privateChat,
                    .itemDetail)
                Spacer(minLength: 0)
                Button {
                    acts.cancel()
                } label: {
                    Text(verbatim: MemoryWords.cancel.text)
                }
                .buttonStyle(.canvas(.line))
                ActButton(
                    ConnectionsWords.send, kind: .ink,
                    state: (acts.carryOn?.state.isAtAnEnd ?? true) ? .ready : .sending
                ) { Task { await acts.send() } }
                .disabled(!acts.text.contains(where: { !$0.isWhitespace }))
            }
            MemoryAfter(control: acts.carryOn, zone: zone)
        }
    }
}

extension CopyUse {
    /// Whether the change may be deleted.
    fileprivate var mayDelete: Bool {
        switch self {
        case .free, .review: true
        case .loading, .failed, .held: false
        }
    }
}

/// "Delete these changes", then the field the copy's name is typed in, and
/// what the delete did.
private struct CopyDeletePart: View {
    let change: CopyChange
    @Bindable var discard: CopyDiscard
    let context: ScreenContext

    var body: some View {
        VStack(alignment: .leading, spacing: Space.blocks) {
            if discard.isAsking {
                MemoryLineText(
                    [
                        .words(ConnectionsWords.toDeleteType),
                        .record(RecordText(discard.copy.rawValue, look: .mono)),
                    ], role: .note)
                HStack(spacing: Space.blocks) {
                    TextField(text: $discard.typed, prompt: Text(verbatim: "")) {
                        Text(verbatim: ConnectionsWords.copysName.text)
                    }
                    .monoFieldLook()
                    .accessibilityLabel(Text(verbatim: ConnectionsWords.copysName.text))
                    .frame(width: 320)
                    MemoryActButton(
                        ConnectionsWords.delete, kind: .remove,
                        maySend: context.memoryMaySend(Calls.copyDiscard),
                        state: discard.discard?.state
                    ) { Task { await discard.discardIt(change) } }
                    .disabled(!discard.nameMatches)
                    Button {
                        discard.cancel()
                    } label: {
                        Text(verbatim: MemoryWords.cancel.text)
                    }
                    .buttonStyle(.canvas(.line))
                }
            } else {
                MemoryActButton(
                    ConnectionsWords.deleteChanges, kind: .remove,
                    maySend: context.memoryMaySend(Calls.copyDiscard), state: nil
                ) { discard.ask() }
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
