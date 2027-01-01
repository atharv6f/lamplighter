// What stands under the answer of a run that ended: a quiet line when the
// owner should know how it came out, a card for what it changed, with its
// undo, then what can be done with the answer: copy it, open its details, with
// how long it took beside them.

import AppKit
import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// What stands under a run's answer.
struct AnswerFoot: View {
    let line: RunLine
    let chat: OpenChat
    let context: ScreenContext
    /// The undo of each of its changes, where each may have a card.
    @State private var undo: RunUndo?

    init(line: RunLine, chat: OpenChat, context: ScreenContext) {
        self.line = line
        self.chat = chat
        self.context = context
        _undo = State(
            initialValue: context.acts.map {
                RunUndo(
                    session: chat.session, run: line.run, loader: context.source.loader, acts: $0)
            })
    }

    var body: some View {
        VStack(alignment: .leading, spacing: Space.blocks) {
            if line.saysMore { RunNote(line: line, context: context) }
            if context.opens(.undoPlan(session, line.run)) { cards }
            presses
        }
        .task(id: line.listsUndo) {
            guard line.listsUndo, let undo, context.opens(.undoPlan(session, line.run)) else {
                return
            }
            await context.source.loader.holdUntilCancelled(Calls.undoPlan, undo.plan)
        }
        // An undo changed what is left to put back.
        .onChange(of: line.changed) {
            guard let undo else { return }
            Task { await context.source.loader.tryAgain(Calls.undoPlan, undo.plan) }
        }
    }

    @ViewBuilder private var cards: some View {
        if line.listsUndo, let undo, !undo.lines.isEmpty {
            ChangeCards(
                undo: undo, zone: context.zone, today: ownerDay(context.now(), in: context.zone),
                open: { context.navigation.open($0) }, openPlan: openPlan)
        } else if let changed = line.changed {
            AnswerCard {
                TileRow {
                    Tile(changed.kind.icon, .own)
                } title: {
                    Phrase(changed.words, .chatCardTitle)
                } detail: {
                    if let undone = changed.undone { Phrase(undone, .itemDetail) }
                } trailing: {
                    Button(ChatWords.undo.text, action: openPlan).buttonStyle(.canvas(.soft))
                }
            }
        }
    }

    private var presses: some View {
        HStack(spacing: Space.inCard) {
            if let reply = line.reply { ReplyCopy(reply: reply, forms: chat.replyForms) }
            if line.tryAgain != nil, chat.sends != nil, context.source.answersInOtherWays {
                TryAgainPress(line: line, chat: chat, context: context)
            }
            if context.opens(.runDetails(session, line.run)) {
                Button {
                    context.navigation.openChatPanel(.runDetails(session, line.run))
                } label: {
                    PressWords(ChatWords.details)
                }
                .buttonStyle(.press(.link))
            }
            if let took = line.took {
                Phrase(took, .chatStepAside)
                    .monospacedDigit()
                    .accessibilityLabel(Text(verbatim: ChatWords.took(took).text))
            }
        }
    }

    private var session: SessionId { chat.session }

    private func openPlan() { context.navigation.open(.undoPlan(session, line.run)) }
}

/// What the owner should know of the run: how it came out and why, the model
/// that took over, and the skills it used.
private struct RunNote: View {
    let line: RunLine
    let context: ScreenContext
    @Environment(\.ground) private var ground

    var body: some View {
        VStack(alignment: .leading, spacing: Space.inControl) {
            ProofLine(line.result.map { (kind: $0.look.dot, words: $0.words) }) {
                if let failed = line.failed { Text(verbatim: failed.text) }
                if let model = line.tookOver {
                    HStack(spacing: 0) {
                        Text(verbatim: ChatWords.answeredBy.text)
                        RecordTextView(
                            context.source.loader.modelName(model),
                            role: TextRole.chatLine.on(ground))
                    }
                }
                ForEach(line.skills, id: \.rawValue) { skill in
                    HStack(spacing: 0) {
                        Text(verbatim: ChatWords.used.text)
                        ChatLink(record: RecordText(skill.rawValue), role: .chatRunLink) {
                            context.navigation.open(.skill(skill))
                        }
                        .disabled(!context.opens(.skill(skill)))
                    }
                }
            }
            if let note = line.note { ResultReasonView(reason: note) }
        }
    }
}

/// A card for each change of a run, with its own Undo.
private struct ChangeCards: View {
    let undo: RunUndo
    let zone: DrawingZone
    /// The owner's day now, from which a reminder's day is told.
    let today: Day
    /// Opens the page of Lamplighter that a change is on.
    let open: (Route) -> Void
    /// Opens the run's plan, for a change with no plain way back any more.
    let openPlan: () -> Void

    var body: some View {
        ForEach(undo.lines) { line in
            AnswerCard {
                TileRow {
                    Tile(line.reminder == nil ? line.kind.icon : .clock, .own)
                } title: {
                    MarkedTextView(
                        inRow: line.target, role: .chatCardTitle,
                        outsideLabel: ShellWords.fromOutside)
                } detail: {
                    // When it comes says already that a reminder was set.
                    if let said = line.reminder.map({ reminderWhen($0, today: today) }) ?? line.did
                    {
                        Phrase(said, .itemDetail)
                    }
                } trailing: {
                    HStack(spacing: Space.related) {
                        if let page = line.page {
                            Button(OwnPageWords.open.text) { open(page) }
                                .buttonStyle(.canvas(.soft))
                        }
                        if line.canUndo { undoButton(line) }
                    }
                }
            }
        }
        if let pressed = undo.pressed, let apply = pressed.apply {
            ChatUndoAfter(undo: pressed, apply: apply, zone: zone)
        }
    }

    private func undoButton(_ line: RunUndoLine) -> some View {
        Button(ChatWords.undo.text) {
            Task { if await !undo.undo(line.id) { openPlan() } }
        }
        .buttonStyle(.canvas(.soft))
        .disabled(!undo.takesPress)
    }
}

/// "Copy" for the reply above it: the reply as plain text, its marks taken
/// out, so it pastes into a note as it reads. Its menu adds "Copy as Markdown",
/// the reply as the model wrote it.
private struct ReplyCopy: View {
    let reply: ReplyRow
    let forms: ReplyForms

    var body: some View {
        CopyButton(text: { plain }) { icon, words in
            PressWords(words, icon: icon)
        }
        .buttonStyle(.press(.link))
        .contextMenu {
            Button(TextWords.copyAsMarkdown.text) {
                copyForThisMacOnly(
                    MarkedTextView.copy(of: reply.text), to: NSPasteboard.general)
            }
        }
    }

    /// The reply as plain text: from its blocks once the parser read them,
    /// and as written while it is drawn plain.
    private var plain: String {
        // Only the model's words are ever formatted, as the reply above
        // draws them.
        guard reply.text.source == .model, let blocks = forms.blocks(of: reply) else {
            return MarkedTextView.copy(of: reply.text)
        }
        return plainText(of: blocks)
    }
}
