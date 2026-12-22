// The chat's side panel at its route: a run's details, or one step in full.
// It holds the reads it draws from while it is open: the run, the action
// ledger when the service offers it, and the step's saved call.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The side panel a route opens beside its chat.
struct ChatPanelView: View {
    let place: ChatPanelPlace
    let session: SessionId
    let context: ScreenContext
    /// The parts the gate plugged into the chat, for the details' host.
    let parts: [PartLine]
    /// What closing the panel does. Left out, it shows the chat in the
    /// panel's place; a page that draws the panel beside itself, such as
    /// the board, closes it there.
    var onClose: (@MainActor () -> Void)?

    var body: some View {
        content.modifier(ChatPanelReads(place: place, session: session, context: context))
    }

    @ViewBuilder private var content: some View {
        let panel = chatPanel(place, session: session, loader: context.source.loader)
        switch panel {
        case .reading:
            SidePanel(
                title, closeWords: ChatWords.closePanel, closeTip: ChatWords.closePanelTip,
                close: close
            ) {}
        case .failed:
            SidePanel(
                title, closeWords: ChatWords.closePanel, closeTip: ChatWords.closePanelTip,
                close: close
            ) {
                Phrase(ReadWords.couldNotRead, .chatDetailText)
                TextLink(ReadWords.tryAgain, icon: .tryAgain) { Task { await tryAgain() } }
            }
        case .details(let details):
            ChatDetailsPanel(
                details: details, session: session, context: context, parts: parts, close: close)
        case .step(let step):
            ChatStepPanelView(
                step: step, place: place, session: session, context: context, close: close)
        case .undo:
            ChatUndoPanel(session: session, run: place.run, context: context, close: close)
        case .changes(let page):
            ChatChangesPanel(
                page: page, session: session, run: place.run, context: context, close: close)
        }
    }

    private var title: AppWords {
        switch place {
        case .details: ChatWords.details
        case .step: ChatWords.steps
        case .undo: ChatWords.undo
        case .changes: ChatWords.beforeAndAfter
        }
    }

    private func close() {
        if let onClose {
            onClose()
        } else {
            context.navigation.closeChatPanel(of: session)
        }
    }

    private func tryAgain() async {
        let loader = context.source.loader
        await loader.tryAgain(Calls.runGet, RunGetParams(run: place.run))
        if case .step(_, let item) = place {
            await loader.tryAgain(Calls.runStep, RunStepParams(session: session, step: item))
        }
    }
}

/// The reads a panel holds: the run, for the details and a step, the
/// action ledger when the service offers it, and the step's saved call. The
/// undo's panel holds its plan.
private struct ChatPanelReads: ViewModifier {
    let place: ChatPanelPlace
    let session: SessionId
    let context: ScreenContext

    func body(content: Content) -> some View {
        let loader = context.source.loader
        switch place {
        case .details(let run):
            if context.source.store.facts?.offers("run_record") == true {
                content
                    .holdingRead(Calls.runGet, RunGetParams(run: run), in: loader)
                    .holdingRead(Calls.runChanges, RunChangesParams(run: run), in: loader)
            } else {
                content.holdingRead(Calls.runGet, RunGetParams(run: run), in: loader)
            }
        case .step(let run, let item):
            content
                .holdingRead(Calls.runGet, RunGetParams(run: run), in: loader)
                .holdingRead(
                    Calls.runStep, RunStepParams(session: session, step: item), in: loader)
        case .undo(let run):
            content.holdingRead(
                Calls.undoPlan, UndoPlanParams(session: session, run: run), in: loader)
        case .changes(let run):
            content.holdingRead(Calls.runChanges, RunChangesParams(run: run), in: loader)
        }
    }
}

/// A run's details: its result, what it changed, its steps and its facts.
private struct ChatDetailsPanel: View {
    let details: ChatDetails
    let session: SessionId
    let context: ScreenContext
    let parts: [PartLine]
    let close: () -> Void

    var body: some View {
        SidePanel(
            ChatWords.details, closeWords: ChatWords.closePanel, closeTip: ChatWords.closePanelTip,
            close: close
        ) {
            if let result = details.result {
                LabelledPart(ChatWords.result) { resultPart(result) }
            }
            if let changes = details.changes {
                LabelledPart(ChatWords.whatChanged) { changesPart(changes) }
            }
            PartsHost(kind: .chatDetails, plugged: parts, context: context)
            LabelledPart(ChatWords.steps) { stepsPart }
            LabelledPart(ChatWords.runHeading) {
                VStack(alignment: .leading, spacing: Space.inControl) {
                    ForEach(details.facts, id: \.name) { fact in
                        DetailPair(fact.name) { ChatFactView(value: fact.value) }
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

    @ViewBuilder private func changesPart(_ changes: ChatChangesPart) -> some View {
        switch changes {
        case .reading:
            EmptyView()
        case .failed:
            Phrase(ReadWords.couldNotRead, .chatDetailText)
        case .shown(let first, let more, let undone):
            VStack(alignment: .leading, spacing: Space.inControl) {
                ForEach(Array(first.enumerated()), id: \.offset) { _, target in
                    MarkedTextView(
                        inRow: target, role: .chatCode, outsideLabel: ShellWords.fromOutside)
                }
            }
            if more > 0 { Phrase(ChatWords.andMore(more), .chatQuiet) }
            if let undone { Phrase(undone, .chatQuiet) }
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

    @ViewBuilder private var stepsPart: some View {
        switch details.steps {
        case .counted(let words):
            Phrase(words, .chatDetailText)
        case .listed(let rows):
            VStack(alignment: .leading, spacing: 0) {
                ForEach(rows, id: \.number) { row in stepRow(row) }
            }
        }
    }

    @ViewBuilder private func stepRow(_ row: ChatStepRow) -> some View {
        if let item = row.opens, context.opens(.runStep(session, details.run, item)) {
            StepRow(row.number) {
                ChatStepName(name: row.what, role: .step)
            } size: {
                if let size = row.size { Text(verbatim: size.text) }
            } action: {
                context.navigation.openChatPanel(.runStep(session, details.run, item))
            }
        } else {
            // The reply, or a step the service cannot open: the same row,
            // with nothing to open.
            HStack(spacing: Space.blocks) {
                Text(verbatim: "\(row.number)").monospacedDigit().role(.stepAside)
                    .frame(width: 14, alignment: .leading)
                ChatStepName(name: row.what, role: .step)
                    .frame(maxWidth: .infinity, alignment: .leading)
            }
            .padding(.vertical, Space.inControl)
        }
    }
}

/// A fact's value: its parts one after the other, a comma between.
private struct ChatFactView: View {
    let value: [ChatFactValue]

    var body: some View {
        HStack(spacing: 0) {
            ForEach(Array(value.enumerated()), id: \.offset) { index, part in
                if index > 0 { Text(verbatim: ", ") }
                switch part {
                case .words(let words): Text(verbatim: words.text)
                case .record(let text): RecordTextView(text, role: .detailValue)
                }
            }
        }
    }
}

/// A step's name: the app's fixed words, or the tool's own name for a tool
/// this app has no words for.
struct ChatStepName: View {
    let name: StepName
    let role: TextRole

    var body: some View {
        switch name {
        case .words(let words): Phrase(words, role)
        case .tool(let tool): RecordTextView(tool, role: role)
        }
    }
}

/// One step in full: the call as saved, whether the owner was asked, the
/// result as saved, and the model's own words, closed.
private struct ChatStepPanelView: View {
    let step: ChatStepPanel
    let place: ChatPanelPlace
    let session: SessionId
    let context: ScreenContext
    let close: () -> Void
    @State private var whole: MarkedText?
    @State private var wordsOpen = false

    var body: some View {
        SidePanel(
            step.title, closeWords: ChatWords.closePanel, closeTip: ChatWords.closePanelTip,
            close: close
        ) {
            VStack(alignment: .leading, spacing: Space.related) {
                BackLink(ChatWords.details) {
                    context.navigation.openChatPanel(.runDetails(session, place.run))
                }
                ChatStepName(name: step.what, role: .chatStepTitle)
                Phrase(step.when, .chatQuiet)
            }
            LabelledPart(ChatWords.callAsSaved) {
                CodeBox {
                    RecordTextView(step.tool, role: .chatCodeTool)
                    Spacer().frame(height: 4)
                    ForEach(Array(step.arguments.enumerated()), id: \.offset) { _, argument in
                        HStack(alignment: .top, spacing: Space.blocks) {
                            RecordTextView(argument.name, role: .chatCodeName)
                                .frame(width: 64, alignment: .leading)
                            MarkedTextView(
                                argument.value, role: .chatCode,
                                outsideLabel: ShellWords.fromOutside)
                        }
                    }
                }
            }
            // The answer above the rule, not beside it: the rule is
            // selectable text, which gives SwiftUI no baseline to line a
            // row up on.
            LabelledPart(ChatWords.wasItAsked) {
                VStack(alignment: .leading, spacing: Space.inControl) {
                    switch step.asked {
                    case .words(let words): Phrase(words, .chatDetailText)
                    case .notKnown(let text): RecordTextView(text, role: .chatCode)
                    }
                    MarkedTextView(
                        step.rule, role: .chatDetailText, outsideLabel: ShellWords.fromOutside)
                }
            }
            if let result = whole ?? step.result {
                LabelledPart(ChatWords.resultAsSaved) {
                    CodeBox {
                        MarkedTextView(
                            result, role: .chatCode, outsideLabel: ShellWords.fromOutside)
                    }
                    if step.resultFailed { Phrase(ChatWords.toolFailed, .chatQuiet) }
                    if result.cut {
                        TextLink(QuestionWords.showAll) { Task { await readWhole(result) } }
                    }
                }
            }
            if let words = step.modelWords {
                ChatClosedPart(
                    title: ChatWords.whatTheModelWrote, note: step.modelWordsAre,
                    open: $wordsOpen
                ) {
                    MarkedTextView(
                        words, role: .chatDetailText, outsideLabel: ShellWords.fromOutside)
                }
            }
            HStack(spacing: Space.blocks) {
                if let next = step.next, context.opens(.runStep(session, place.run, next.item)) {
                    Button(next.words.text) {
                        context.navigation.openChatPanel(.runStep(session, place.run, next.item))
                    }
                    .buttonStyle(.canvas(.line, height: .small))
                }
                Spacer()
                TextLink(ChatWords.allSteps) {
                    context.navigation.openChatPanel(.runDetails(session, place.run))
                }
            }
        }
    }

    private func readWhole(_ cut: MarkedText) async {
        whole = await chatWholeText(cut, client: context.source.client)
    }
}

/// A part that opens only when asked: its title, a quiet word on what it
/// is, and a chevron.
private struct ChatClosedPart<Content: View>: View {
    let title: AppWords
    let note: AppWords
    @Binding var open: Bool
    @ViewBuilder let content: Content

    var body: some View {
        VStack(alignment: .leading, spacing: Space.related) {
            Rectangle().fill(Palette.line).frame(height: 1)
            Button {
                open.toggle()
            } label: {
                HStack(spacing: Space.blocks) {
                    IconView(.chev, size: .size12).foregroundStyle(Palette.ink3)
                        .rotationEffect(.degrees(open ? 90 : 0))
                    Phrase(title, .chatClosedTitle)
                    Phrase(note, .chatClosedNote).frame(maxWidth: .infinity, alignment: .leading)
                }
                .padding(.vertical, Space.inControl)
                .contentShape(Rectangle())
            }
            .buttonStyle(.press(.row))
            .accessibilityValue(Text(verbatim: open ? ChatWords.shown.text : ChatWords.closed.text))
            if open { content }
        }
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
