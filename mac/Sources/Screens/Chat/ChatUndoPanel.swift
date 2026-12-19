// The undo's panel beside a chat: the plan in its three groups, then the
// yes, which puts back exactly the plan shown, and "Keep everything", which
// closes the panel. A plan that changed since it was shown comes back as
// the new plan, with the service's message above it.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The undo of one run.
struct ChatUndoPanel: View {
    let session: SessionId
    let run: RunId
    let context: ScreenContext
    let close: () -> Void
    @State private var undo: ChatUndo

    init(session: SessionId, run: RunId, context: ScreenContext, close: @escaping () -> Void) {
        self.session = session
        self.run = run
        self.context = context
        self.close = close
        _undo = State(
            initialValue: ChatUndo(
                session: session, run: run, loader: context.source.loader, acts: context.acts))
    }

    var body: some View {
        SidePanel(
            ChatWords.undo, closeWords: ChatWords.closePanel, closeTip: ChatWords.closePanelTip,
            close: close
        ) {
            switch undo.page {
            case .reading:
                EmptyView()
            case .failed(let failure):
                ChatUndoNotRead(failure: failure) { Task { await undo.readPlanAgain() } }
            case .plan(let plan):
                planParts(plan)
            case .done(let words, let left):
                Phrase(words, .chatDetailText)
                if !left.isEmpty {
                    ChatUndoGroupView(heading: ChatWords.notPutBack, lines: left)
                }
                TextLink(ChatWords.closePanel, action: close)
            }
        }
    }

    @ViewBuilder private func planParts(_ plan: ChatUndoPlan) -> some View {
        Phrase(ChatWords.readThePlan, .chatDetailText)
        Phrase(ChatWords.thisRun, .label)
        VStack(alignment: .leading, spacing: Space.inCard) {
            ForEach(Array(plan.groups.enumerated()), id: \.offset) { index, group in
                if index > 0 { Rectangle().fill(Palette.line).frame(height: 1) }
                ChatUndoGroupView(heading: group.heading, lines: group.lines)
            }
        }
        if context.opens(.runChanges(session, run)) {
            TextLink(ChatWords.seeEachFile) {
                context.navigation.openChatPanel(.runChanges(session, run))
            }
        }
        if let apply = undo.apply {
            ChatUndoAfter(undo: undo, apply: apply, zone: context.source.loader.ownerZone)
            // Side by side from the left, as the buttons of the chat's other
            // panels and of a stopped run are.
            HStack(spacing: Space.blocks) {
                if let yes = plan.yes {
                    Button(yes.text) { Task { await undo.agree(to: plan) } }
                        .buttonStyle(.canvas(.ink))
                        .disabled(!apply.state.isAtAnEnd)
                }
                Button(ChatWords.keepEverything.text, action: close)
                    .buttonStyle(.canvas(.line))
            }
        }
    }
}

/// One group of the plan: its heading and count, then each action with
/// why it is there.
private struct ChatUndoGroupView: View {
    let heading: AppWords
    let lines: [ChatUndoLine]

    var body: some View {
        VStack(alignment: .leading, spacing: Space.inControl) {
            HStack {
                Phrase(heading, .result)
                Spacer()
                Text(verbatim: countWords(lines.count).text).role(.stepAside)
            }
            ForEach(lines, id: \.effect) { line in
                VStack(alignment: .leading, spacing: Space.inControl) {
                    MarkedTextView(
                        inRow: line.target, role: .chatCode, outsideLabel: ShellWords.fromOutside)
                    if let reason = line.reason {
                        MarkedTextView(
                            reason, role: .chatDetailText, outsideLabel: ShellWords.fromOutside)
                    }
                    ForEach(line.notes, id: \.self) { Phrase($0, .chatQuiet) }
                }
            }
        }
    }
}

/// The yes past its press: the service's challenge in its card, and the
/// lines after the act with what they offer.
private struct ChatUndoAfter: View {
    let undo: ChatUndo
    let apply: ActControl<UndoApplyParams, UndoApplyReturns>
    let zone: DrawingZone

    var body: some View {
        if let card = apply.card {
            ChallengeCardView(
                card: card, state: apply.state, zone: zone,
                confirm: { Task { await undo.confirm() } }, cancel: { apply.cancel() })
        }
        if let after = actAfter(
            apply.state, canTryAgain: apply.canTryAgain, proofNotPossible: apply.proofNotPossible)
        {
            ActAfterLines(after, drawing: [.tryAgain, .seeWhatWasSaved]) { offer in
                switch offer {
                case .tryAgain: Task { await undo.tryAgain() }
                case .seeWhatWasSaved:
                    apply.seeWhatWasSaved()
                    Task { await undo.readPlanAgain() }
                case .pressAgain, .openWorkingChat: break
                }
            }
        }
    }
}

/// A plan that could not be read: the service's message when it gave one,
/// such as a run of the chat still open, and "Try again".
private struct ChatUndoNotRead: View {
    let failure: ReadFailure
    let retry: () -> Void

    var body: some View {
        if case .refused(let refusal) = failure {
            MarkedTextView(
                refusal.message, role: .chatDetailText, outsideLabel: ShellWords.fromOutside)
        } else {
            Phrase(ReadWords.couldNotRead, .chatDetailText)
        }
        TextLink(ReadWords.tryAgain, icon: .tryAgain, action: retry)
    }
}
