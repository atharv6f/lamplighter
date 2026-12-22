// A run's details beside its chat: its duration, cost and cache hit rate at
// the top, then what it changed, how it came out when that needs saying,
// what it read, where its time and tokens went, and its model.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// A run's details.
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
            close: close
        ) {
            if !details.figures.isEmpty { figures }
            if let changes = details.changes {
                LabelledPart(ChatWords.changes) { changesPart(changes) }
            }
            PartsHost(kind: .chatDetails, plugged: parts, context: context)
            if let result = details.result {
                LabelledPart(ChatWords.result) { resultPart(result) }
            }
            if let sources = details.sources {
                LabelledPart(ChatWords.sources) { sourcesPart(sources) }
            }
            LabelledPart(ChatWords.timeline) { timelinePart }
            if let tokens = details.tokens {
                LabelledPart(ChatWords.tokens) { TokensView(tokens: tokens) }
            }
            if !details.models.isEmpty || details.sent != nil {
                LabelledPart(ChatWords.model) { modelPart }
            }
        }
    }

    private var place: StepPlace {
        StepPlace(session: session, run: details.run, context: context)
    }

    private var figures: some View {
        HStack(alignment: .top, spacing: Space.inCard) {
            ForEach(details.figures, id: \.name) { figure in
                VStack(alignment: .leading, spacing: Space.inControl) {
                    Phrase(figure.value, .detailFigure)
                    Phrase(figure.name, .chatQuiet)
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                .accessibilityElement(children: .combine)
            }
        }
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
        switch result.reason {
        case .words(let words)?:
            Phrase(words, .chatDetailText)
        case .evidence(let evidence)?:
            MarkedTextView(evidence, role: .chatDetailText, outsideLabel: ShellWords.fromOutside)
        case nil:
            EmptyView()
        }
    }

    private func sourcesPart(_ sources: ChatSources) -> some View {
        VStack(alignment: .leading, spacing: Space.related) {
            ForEach(Array(sources.first.enumerated()), id: \.offset) { _, source in
                DetailRow(icon: source.kind.icon) {
                    MarkedTextView(
                        inRow: source.name, role: .chatStep, outsideLabel: ShellWords.fromOutside)
                }
            }
            if sources.more > 0 { Phrase(ChatWords.andMore(sources.more), .chatQuiet) }
        }
    }

    @ViewBuilder private var timelinePart: some View {
        switch details.timeline {
        case .counted(let words):
            HStack(spacing: Space.blocks) {
                Phrase(words, .chatDetailText)
                Spacer(minLength: 0)
                openTrace
            }
        case .shown(let rows):
            HStack(spacing: Space.blocks) {
                ColourKey(colour: Palette.teal, words: ChatWords.modelTime)
                ColourKey(colour: Palette.soft, words: ChatWords.toolTime)
                Spacer(minLength: 0)
                openTrace
            }
            VStack(alignment: .leading, spacing: 0) {
                ForEach(Array(rows.enumerated()), id: \.offset) { _, row in timelineRow(row) }
            }
        }
        traceNote
    }

    /// A row opens its call in Phoenix, or where that cannot open, a tool's
    /// row opens the call's record here.
    @ViewBuilder private func timelineRow(_ row: TimelineRow) -> some View {
        if tracePort != nil {
            Button {
                open(row.trace)
            } label: {
                TimelineRowView(row: row)
            }
            .buttonStyle(.press(.row))
            .disabled(traces.opening)
        } else if let step = row.opens, place.opens(step) {
            Button {
                place.openRecord(of: step)
            } label: {
                TimelineRowView(row: row)
            }
            .buttonStyle(.press(.row))
        } else {
            TimelineRowView(row: row)
        }
    }

    /// Phoenix's port, where this app can open the browser. The trial app
    /// has no way out to it, by design.
    private var tracePort: Int? {
        context.stepSource == .trial ? nil : details.tracePort
    }

    @ViewBuilder private var openTrace: some View {
        if tracePort != nil {
            TextLink(
                traces.opening ? TracePressWords.opening : TracePressWords.open, icon: .openOutside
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

    private var modelPart: some View {
        VStack(alignment: .leading, spacing: Space.blocks) {
            ForEach(Array(details.models.enumerated()), id: \.offset) { _, model in
                HStack(alignment: .top, spacing: Space.related) {
                    IconView(model.onThisMac ? .thisMac : .openOutside, size: .size14)
                        .foregroundStyle(Palette.ink3)
                    VStack(alignment: .leading, spacing: 0) {
                        RecordTextView(model.name, role: .detailValue)
                        Phrase(
                            model.onThisMac ? ChatWords.runsHere : ChatWords.runsElsewhere,
                            .chatQuiet)
                    }
                }
            }
            if let sent = details.sent { Phrase(sent, .chatQuiet) }
        }
    }
}

/// A line of the panel led by an icon.
private struct DetailRow<Content: View>: View {
    let icon: Icon
    @ViewBuilder let content: Content

    var body: some View {
        HStack(spacing: Space.related) {
            IconView(icon, size: .size14).foregroundStyle(Palette.ink3)
            content.frame(maxWidth: .infinity, alignment: .leading)
        }
    }
}

/// A colour of a bar and what it stands for.
private struct ColourKey: View {
    let colour: Color
    let words: AppWords

    var body: some View {
        HStack(spacing: Space.inControl) {
            ColourKeyMark(colour: colour)
            Phrase(words, .chatQuiet)
        }
    }
}

/// The small square of a bar's colour.
private struct ColourKeyMark: View {
    let colour: Color

    var body: some View {
        RoundedRectangle(cornerRadius: Radius.mark).fill(colour).frame(width: 8, height: 8)
    }
}

/// One stretch of the run: who worked, its bar at its place in the whole
/// run, and its time.
private struct TimelineRowView: View {
    let row: TimelineRow
    private let barWidth: CGFloat = 96

    var body: some View {
        HStack(spacing: Space.related) {
            IconView(icon, size: .size14).foregroundStyle(Palette.ink3)
            VStack(alignment: .leading, spacing: 0) {
                ChatStepName(name: row.name, role: .timelineName)
                if row.waitedForYou { Phrase(ChatWords.waitedForYou, .chatQuiet) }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            ZStack(alignment: .leading) {
                Capsule().fill(Palette.fill)
                // Never so thin that a short stretch cannot be seen.
                Capsule().fill(isModels ? Palette.teal : Palette.soft)
                    .frame(width: max(3, barWidth * row.length))
                    .offset(x: min(barWidth * row.start, barWidth - 3))
            }
            .frame(width: barWidth, height: 6)
            .accessibilityHidden(true)
            Phrase(row.took, .timelineTime).frame(width: 64, alignment: .trailing)
        }
        .frame(minHeight: 28)
        .contentShape(Rectangle())
        .accessibilityElement(children: .combine)
    }

    private var isModels: Bool {
        row.worker == .thinking || row.worker == .response
    }

    private var icon: Icon {
        switch row.worker {
        case .thinking: .thought
        case .response: .response
        case .check: .passed
        case .tool(let kind): kind.icon
        }
    }
}

/// The run's tokens: a bar split between those read from the cache and those
/// sent anew, then each count.
private struct TokensView: View {
    let tokens: RunTokens

    var body: some View {
        VStack(alignment: .leading, spacing: Space.related) {
            if let cache = tokens.cache {
                GeometryReader { room in
                    HStack(spacing: 0) {
                        Rectangle().fill(Palette.teal)
                            .frame(width: room.size.width * min(max(cache.share, 0), 1))
                        Rectangle().fill(Palette.soft)
                    }
                    .clipShape(Capsule())
                }
                .frame(height: 8)
                .accessibilityHidden(true)
            }
            VStack(alignment: .leading, spacing: Space.inControl) {
                total(ChatWords.tokensInput, tokens.input)
                if let cache = tokens.cache {
                    part(
                        ChatWords.tokensCached, cache.cached, cache.cachedPercent, Palette.teal)
                    part(
                        ChatWords.tokensNotCached, cache.notCached, cache.notCachedPercent,
                        Palette.soft)
                }
                total(ChatWords.tokensOutput, tokens.output)
            }
        }
    }

    private func total(_ name: AppWords, _ count: AppWords) -> some View {
        HStack(spacing: Space.related) {
            Phrase(name, .detailTotal).frame(maxWidth: .infinity, alignment: .leading)
            Phrase(count, .detailTotal)
        }
        .accessibilityElement(children: .combine)
    }

    private func part(
        _ name: AppWords, _ count: AppWords, _ percent: AppWords, _ colour: Color
    ) -> some View {
        HStack(spacing: Space.related) {
            ColourKeyMark(colour: colour)
            Phrase(name, .chatDetailText).frame(maxWidth: .infinity, alignment: .leading)
            Phrase(percent, .timelineTime)
            Phrase(count, .detailCount).frame(minWidth: 56, alignment: .trailing)
        }
        .padding(.leading, Space.inCard)
        .accessibilityElement(children: .combine)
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
