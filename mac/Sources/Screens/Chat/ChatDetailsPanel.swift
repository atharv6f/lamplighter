// One answer's details beside its chat: the message it answers, what it
// changed, how it came out when that needs saying, what it read, what it took
// and where its time went. Its tokens and its trace show with Developer on.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// One answer's details.
struct ChatDetailsPanel: View {
    let details: ChatDetails
    let session: SessionId
    let context: ScreenContext
    let parts: [PartLine]
    let close: () -> Void
    @State private var traces = TracePress()

    var body: some View {
        SidePanel(
            ChatWords.details, closeWords: ChatWords.closePanel, closeTip: ChatWords.closePanelTip,
            width: .narrow, back: toTheChat, close: close
        ) {
            if case .shown(let use)? = details.use, let said = use.said {
                MarkedTextView(said, role: .detailMessage, outsideLabel: ShellWords.fromOutside)
            }
            if let changes = details.changes {
                LabelledPart(ChatWords.changes) { changesPart(changes) }
            }
            PartsHost(kind: .chatDetails, plugged: parts, context: context)
            if let result = details.result {
                LabelledPart(ChatWords.result) { resultPart(result) }
            }
            if let use = details.use { usePart(use) }
            if context.showsDeveloper { developerPart }
        }
    }

    /// Back to the whole chat's details, from a service that counts them.
    private var toTheChat: PanelBack? {
        guard context.opens(.chatDetails(session)) else { return nil }
        return PanelBack(ChatWords.detailsOfChat) {
            context.navigation.openChatPanel(.chatDetails(session))
        }
    }

    @ViewBuilder private func usePart(_ use: ChatUsePart) -> some View {
        switch use {
        case .reading:
            EmptyView()
        case .failed:
            Phrase(ReadWords.couldNotRead, .chatDetailText)
        case .shown(let use):
            ChatCreatedPart(created: use.created, session: session, context: context)
            ChatSourcesPart(sources: use.sources)
            LabelledPart(ChatWords.usage) { ChatFiguresView(use: use) }
            if !use.steps.isEmpty {
                LabelledPart(ChatWords.timeByStep) { steps(use.steps) }
            }
        }
    }

    private func steps(_ steps: [ChatUseStep]) -> some View {
        VStack(alignment: .leading, spacing: Space.related) {
            ForEach(Array(steps.enumerated()), id: \.offset) { _, step in
                FigureLine(value: step.time) {
                    ChatStepName(name: step.name, role: .chatDetailText)
                }
            }
        }
    }

    /// What the model was sent, and the way to it in Phoenix.
    @ViewBuilder private var developerPart: some View {
        if let tokens = details.tokens {
            LabelledPart(ChatWords.tokens) { TokensView(tokens: tokens) }
        }
        openTrace
        traceNote
    }

    @ViewBuilder private func changesPart(_ changes: ChatChangesPart) -> some View {
        switch changes {
        case .reading:
            EmptyView()
        case .failed:
            Phrase(ReadWords.couldNotRead, .chatDetailText)
        case .shown(let first, let more, let undone):
            VStack(alignment: .leading, spacing: Space.related) {
                ForEach(Array(first.enumerated()), id: \.offset) { _, change in
                    DetailRow(icon: change.kind.icon) { StepLineView(line: change.line) }
                }
                if more > 0 { Phrase(ChatWords.andMore(more), .chatQuiet) }
                if let undone { Phrase(undone, .chatQuiet) }
            }
            HStack(spacing: Space.inCard) {
                if context.opens(.runChanges(session, details.run)) {
                    TextLink(ChatWords.beforeAndAfter) {
                        context.navigation.openChatPanel(.runChanges(session, details.run))
                    }
                }
                if details.canUndo, context.opens(.undoPlan(session, details.run)) {
                    TextLink(ChatWords.undo, icon: .undo) {
                        context.navigation.openChatPanel(.undoPlan(session, details.run))
                    }
                }
            }
        }
    }

    @ViewBuilder private func resultPart(_ result: RunResult) -> some View {
        Outcome(result.look.dot, result.words)
        if let reason = result.reason { ResultReasonView(reason: reason) }
    }

    /// Phoenix's port, where this app can open the browser. The trial app
    /// has no way out to it, by design.
    private var tracePort: Int? {
        context.stepSource == .trial ? nil : details.tracePort
    }

    @ViewBuilder private var openTrace: some View {
        if tracePort != nil {
            ChatLink(
                traces.opening ? TracePressWords.opening : TracePressWords.open,
                icon: .openOutside, role: .openTrace
            ) { open(.run) }
            .disabled(traces.opening)
        }
    }

    /// Why the last press opened nothing.
    @ViewBuilder private var traceNote: some View {
        switch traces.problem {
        case .said(let why)?:
            MarkedTextView(why, role: .chatDetailText, outsideLabel: ShellWords.fromOutside)
        case .words(let words)?:
            Phrase(words, .chatDetailText)
        case nil:
            EmptyView()
        }
    }

    private func open(_ trace: TracePlace) {
        // A picture has no opener: there a press opens nothing.
        guard let port = tracePort, let opener = context.opener else { return }
        Task {
            await traces.open(
                trace, of: details.run, port: port, client: context.source.client, opener: opener)
        }
    }
}

/// A line of the panel led by an icon.
struct DetailRow<Content: View>: View {
    let icon: Icon
    @ViewBuilder let content: Content

    var body: some View {
        HStack(spacing: Space.related) {
            IconView(icon, size: .size14).foregroundStyle(Palette.ink3)
            content.frame(maxWidth: .infinity, alignment: .leading)
        }
    }
}

/// The answer's tokens: what was sent, how much of it the model had already,
/// and what it wrote.
private struct TokensView: View {
    let tokens: RunTokens

    var body: some View {
        VStack(alignment: .leading, spacing: Space.related) {
            line(ChatWords.tokensInput, tokens.input)
            if let part = tokens.fromCache { line(ChatWords.tokensCached, part) }
            line(ChatWords.tokensOutput, tokens.output)
        }
    }

    private func line(_ name: AppWords, _ count: AppWords) -> some View {
        FigureLine(value: count) { Phrase(name, .chatDetailText) }
    }
}

extension VerdictLook {
    /// The dot that draws the verdict.
    var dot: DotKind {
        switch self {
        case .pass: .pass
        case .light: .light
        case .fail: .fail
        case .unknown: .unknown
        case .doubt: .needs
        }
    }
}
