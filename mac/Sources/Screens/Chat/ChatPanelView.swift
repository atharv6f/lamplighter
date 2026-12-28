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
                width: width, close: close
            ) {}
        case .failed:
            SidePanel(
                title, closeWords: ChatWords.closePanel, closeTip: ChatWords.closePanelTip,
                width: width, close: close
            ) {
                Phrase(ReadWords.couldNotRead, .chatDetailText)
                TextLink(ReadWords.tryAgain, icon: .tryAgain) { Task { await tryAgain() } }
            }
        case .chat(let use):
            WholeChatPanel(use: use, session: session, context: context, close: close)
        case .details(let details):
            ChatDetailsPanel(
                details: details, session: session, context: context, parts: parts, close: close
            )
            // Another run's panel starts afresh: what a press on this one
            // came to is not said of that one.
            .id(details.run)
        case .step(let step):
            if let run = place.run {
                ChatStepPanelView(
                    step: step, run: run, session: session, context: context, close: close)
            }
        case .undo:
            if let run = place.run {
                ChatUndoPanel(session: session, run: run, context: context, close: close)
            }
        case .changes(let page):
            if let run = place.run {
                ChatChangesPanel(
                    page: page, session: session, run: run, context: context, close: close)
            }
        }
    }

    private var title: AppWords {
        switch place {
        case .chat, .details: ChatWords.details
        case .step: ChatWords.step
        case .undo: ChatWords.undo
        case .changes: ChatWords.beforeAndAfter
        }
    }

    private var width: PanelWidth {
        switch place {
        case .chat, .details: .narrow
        case .step, .undo, .changes: .wide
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
        if case .chat = place {
            await loader.tryAgain(Calls.usageChat, UsageChatParams(session: session))
        }
        if let run = place.run {
            await loader.tryAgain(Calls.runGet, RunGetParams(run: run))
        }
        if case .step(_, let item) = place {
            await loader.tryAgain(Calls.runStep, RunStepParams(session: session, step: item))
        }
    }
}

/// The reads a panel holds: what a chat or an answer took, the run, for the
/// details and a step, the action ledger, and the step's saved call, each when
/// the service offers it. The undo's panel holds its plan.
private struct ChatPanelReads: ViewModifier {
    let place: ChatPanelPlace
    let session: SessionId
    let context: ScreenContext

    func body(content: Content) -> some View {
        let loader = context.source.loader
        switch place {
        case .chat:
            content.holdingRead(
                Calls.usageChat, UsageChatParams(session: session), in: loader)
        case .details(let run):
            content
                .holdingRead(Calls.runGet, RunGetParams(run: run), in: loader)
                .modifier(AnswerReads(run: run, context: context))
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

/// What an answer took, and the changes it made, from a service that keeps
/// them.
private struct AnswerReads: ViewModifier {
    let run: RunId
    let context: ScreenContext

    func body(content: Content) -> some View {
        let loader = context.source.loader
        let facts = context.source.store.facts
        let counted = facts?.offers("usage") == true
        let recorded = facts?.offers("run_record") == true
        content
            .task(id: "\(run.rawValue) \(counted)") {
                guard counted else { return }
                await loader.holdUntilCancelled(Calls.usageAnswer, UsageAnswerParams(run: run))
            }
            .task(id: "\(run.rawValue) \(recorded)") {
                guard recorded else { return }
                await loader.holdUntilCancelled(Calls.runChanges, RunChangesParams(run: run))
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
    let run: RunId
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
                    context.navigation.openChatPanel(.runDetails(session, run))
                }
                ChatStepName(name: step.what, role: .chatStepTitle)
                Phrase(step.when, .chatQuiet)
            }
            LabelledPart(ChatWords.input) {
                CodeBox {
                    RecordTextView(step.tool, role: .chatCodeTool)
                        .level(.code.inMono, with: .code)
                    Spacer().frame(height: 4)
                    ForEach(Array(step.arguments.enumerated()), id: \.offset) { _, argument in
                        HStack(alignment: .top, spacing: Space.blocks) {
                            RecordTextView(argument.name, role: .chatCodeName)
                                .level(.code.inMono, with: .code)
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
                LabelledPart(ChatWords.output) {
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
                    title: step.modelWordsTitle, open: $wordsOpen
                ) {
                    MarkedTextView(
                        words, role: .chatDetailText, outsideLabel: ShellWords.fromOutside)
                }
            }
            HStack(spacing: Space.blocks) {
                if let next = step.next, context.opens(.runStep(session, run, next.item)) {
                    Button(next.words.text) {
                        context.navigation.openChatPanel(.runStep(session, run, next.item))
                    }
                    .buttonStyle(.canvas(.line, height: .small))
                }
                Spacer()
                TextLink(ChatWords.allSteps) {
                    context.navigation.openChatPanel(.runDetails(session, run))
                }
            }
        }
    }

    private func readWhole(_ cut: MarkedText) async {
        whole = await chatWholeText(cut, client: context.source.client)
    }
}

/// A part that opens only when asked: a chevron and its title.
private struct ChatClosedPart<Content: View>: View {
    let title: AppWords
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
                        .frame(maxWidth: .infinity, alignment: .leading)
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
