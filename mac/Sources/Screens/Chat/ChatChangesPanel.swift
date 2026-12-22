// Each change a run made, beside its chat: the action's target from the
// ledger, whether it happened, and each path it changed. A file's contents
// before and after are read and shown whole when the owner asks, one under
// the other.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The run's changes.
struct ChatChangesPanel: View {
    let page: ChatChangesPage
    let session: SessionId
    let run: RunId
    let context: ScreenContext
    let close: () -> Void
    @State private var showsAll = false

    var body: some View {
        SidePanel(
            ChatWords.beforeAndAfter, closeWords: ChatWords.closePanel,
            closeTip: ChatWords.closePanelTip, close: close
        ) {
            Phrase(ChatWords.changesFromRecord, .chatDetailText)
            switch page {
            case .reading:
                EmptyView()
            case .failed:
                Phrase(ReadWords.couldNotRead, .chatDetailText)
                TextLink(ReadWords.tryAgain, icon: .tryAgain) {
                    Task {
                        await context.source.loader.tryAgain(
                            Calls.runChanges, RunChangesParams(run: run))
                    }
                }
            case .shown(let rows):
                let shown = showsAll ? rows : Array(rows.prefix(chatChangesShownFirst))
                VStack(alignment: .leading, spacing: Space.inCard) {
                    ForEach(Array(shown.enumerated()), id: \.element.effect) { index, row in
                        if index > 0 { Rectangle().fill(Palette.line).frame(height: 1) }
                        ChatChangeRowView(row: row, context: context)
                    }
                }
                if rows.count > shown.count {
                    TextLink(ChatWords.showTheOther(rows.count - shown.count)) { showsAll = true }
                }
            }
            HStack(spacing: Space.inCard) {
                if context.source.store.runs[run].map(runOffersUndo) == true,
                    context.opens(.undoPlan(session, run))
                {
                    TextLink(ChatWords.undo, icon: .undo) {
                        context.navigation.openChatPanel(.undoPlan(session, run))
                    }
                }
                if context.opens(.runDetails(session, run)) {
                    TextLink(ChatWords.details) {
                        context.navigation.openChatPanel(.runDetails(session, run))
                    }
                }
            }
        }
    }
}

/// The changes shown before "Show the other 6", as the canvas draws them.
private let chatChangesShownFirst = 3

/// One action: its target, whether it happened, and its paths, read while
/// the row is on screen.
private struct ChatChangeRowView: View {
    let row: ChatChangeRow
    let context: ScreenContext

    var body: some View {
        VStack(alignment: .leading, spacing: Space.related) {
            MarkedTextView(inRow: row.target, role: .chatCode, outsideLabel: ShellWords.fromOutside)
            if let state = row.state {
                switch state {
                case .words(let words): Phrase(words, .chatQuiet)
                case .notKnown(let text): RecordTextView(text, role: .chatCodeName)
                }
            }
            switch row.paths {
            case .reading:
                EmptyView()
            case .failed:
                Phrase(ReadWords.couldNotRead, .chatQuiet)
            case .shown(let paths, let whyNot):
                ForEach(Array(paths.enumerated()), id: \.offset) { _, path in
                    ChatPathView(path: path, context: context)
                }
                if let whyNot {
                    MarkedTextView(whyNot, role: .chatQuiet, outsideLabel: ShellWords.fromOutside)
                }
            }
        }
        .holdingRead(
            Calls.runChange, RunChangeParams(effect: row.effect), in: context.source.loader)
    }
}

/// One path: what happened to it, and its contents before and after when
/// asked for.
private struct ChatPathView: View {
    let path: ChatPathChange
    let context: ScreenContext
    @State private var before: ChatContents = .notAsked
    @State private var after: ChatContents = .notAsked

    var body: some View {
        VStack(alignment: .leading, spacing: Space.inControl) {
            HStack(spacing: Space.related) {
                Phrase(path.what, .stepAside)
                if let name = path.path {
                    RecordTextView(name, role: .chatCodeName)
                }
            }
            HStack(spacing: Space.inCard) {
                if let blob = path.before, before == .notAsked {
                    TextLink(ChatWords.showBefore) {
                        before = .reading
                        Task { before = await read(blob) }
                    }
                }
                if let blob = path.after, after == .notAsked {
                    TextLink(ChatWords.showAfter) {
                        after = .reading
                        Task { after = await read(blob) }
                    }
                }
            }
            contents(before, label: ChatWords.showBefore)
            contents(after, label: ChatWords.showAfter)
        }
    }

    @ViewBuilder private func contents(_ contents: ChatContents, label: AppWords) -> some View {
        switch contents {
        case .notAsked, .reading:
            EmptyView()
        case .shown(let text):
            WholeCode(text: text, outsideLabel: ShellWords.fromOutside)
                .accessibilityLabel(Text(verbatim: label.text))
        case .notShown:
            Phrase(ChatWords.notShown, .chatQuiet)
        }
    }

    private func read(_ blob: BlobRef) async -> ChatContents {
        guard let text = await chatFileContents(blob, client: context.source.client) else {
            return .notShown
        }
        return .shown(text)
    }
}

/// A file's contents in the panel.
private enum ChatContents: Equatable {
    case notAsked, reading, shown(MarkedText), notShown
}
