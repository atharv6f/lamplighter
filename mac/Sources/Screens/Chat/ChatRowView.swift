// One row of a chat: the owner's message with where it is, the reply, the
// service's notice with what the owner can do about how a run ended, the
// quiet line under a run, the steps of a run at work, a line across the
// chat, and the one-line rows of what was allowed or asked. An item another
// area draws goes to that area's part.

import AppKit
import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// One row of a chat.
struct ChatRowView: View {
    let row: ChatRow
    let session: SessionId
    let chat: OpenChat
    let context: ScreenContext
    @Environment(\.chatParts) private var parts
    @Environment(\.ground) private var ground

    var body: some View {
        switch row {
        case .message(let message):
            MessageRowView(message: message, chat: chat, context: context)
                .environment(\.chatMessage, message)
        case .reply(let reply):
            ReplyRowView(reply: reply, forms: chat.replyForms)
        case .notice(let notice):
            NoticeRowView(notice: notice, session: session, chat: chat, context: context)
        case .runLine(let line):
            RunLineView(line: line, session: session, forms: chat.replyForms, context: context)
        case .stepsAtWork(_, let steps):
            StepsAtWorkView(steps: steps, context: context)
        case .divider(_, let words):
            ChatDivider {
                MarkedTextView(
                    words, role: TextRole.chatLine.on(ground),
                    outsideLabel: ShellWords.fromOutside)
            }
        case .undone(_, let words):
            ChatDivider { Phrase(words, TextRole.chatLine.on(ground)) }
        case .asked(let asked):
            AskedRowView(asked: asked)
        case .question(let question):
            // The open question's ask card is the questions area's part.
            PartsHost(kind: .chatItem, plugged: parts, context: context)
                .environment(\.chatItem, .question(question))
        case .handedOn(let item):
            PartsHost(kind: .chatItem, plugged: parts, context: context)
                .environment(\.chatItem, item)
        case .privateWrote(_, let words):
            Notice {
                Phrase(words, TextRole.notice.on(ground))
            } actions: {
                if context.opens(.settings(.limits)) {
                    ChatLink(ChatWords.whatPrivateDoesNotCover) {
                        context.navigation.open(.settings(.limits))
                    }
                }
            }
        }
    }
}

/// The owner's message on the right, and under it where it is while it is
/// not yet simply saved.
private struct MessageRowView: View {
    let message: MessageRow
    let chat: OpenChat
    let context: ScreenContext
    @Environment(\.chatParts) private var parts
    @Environment(\.ground) private var ground

    var body: some View {
        VStack(alignment: .trailing, spacing: Space.related) {
            OwnerMessage {
                switch message.text {
                case .saved(let text):
                    MarkedTextView(
                        text, role: TextRole.chatMessage.on(ground),
                        outsideLabel: ShellWords.fromOutside)
                case .typed(let text):
                    RecordTextView(text, role: TextRole.chatMessage.on(ground))
                }
            }
            moment
        }
    }

    @ViewBuilder private var moment: some View {
        let note = TextRole.note.on(ground)
        switch message.moment {
        case .saved:
            EmptyView()
        case .sending:
            Phrase(ChatWords.sending, note)
        case .sent:
            Phrase(ChatWords.sent, note)
        case .waiting(let ahead):
            if let ahead {
                WaitingLine(ahead: ahead)
            }
        case .kept:
            Phrase(ChatWords.kept, note)
            PartsHost(kind: .chatRowControl, plugged: parts, context: context)
        case .takenBack:
            Phrase(ChatWords.takenBack, note)
        case .notConfirmed:
            HStack(spacing: Space.inCard) {
                Phrase(ActWords.notConfirmed, note)
                ChatLink(ActWords.offer(.tryAgain)) { press { await $0.tryAgain(send) } }
                ChatLink(ActWords.offer(.seeWhatWasSaved)) {
                    press { await $0.seeWhatWasSaved(send) }
                }
            }
        case .notKnown:
            HStack(spacing: Space.inCard) {
                Phrase(ChatWords.notKnownWhetherSaved, note)
                ChatLink(ActWords.offer(.seeWhatWasSaved)) {
                    press { await $0.seeWhatWasSaved(send) }
                }
            }
        }
    }

    /// The send's number, for a row on its way.
    private var send: Int { message.send ?? 0 }

    private func press(_ act: @escaping @MainActor (ChatSends) async -> Void) {
        guard let sends = chat.sends else { return }
        Task { await act(sends) }
    }
}

/// Under a waiting message: what it waits behind.
private struct WaitingLine: View {
    let ahead: WorkAhead
    @Environment(\.ground) private var ground

    var body: some View {
        let role = TextRole.notice.on(ground)
        HStack(alignment: .firstTextBaseline, spacing: Space.blocks) {
            Dot(.idle, size: .size7)
            switch ahead {
            case .job(let job):
                HStack(spacing: 0) {
                    Phrase(ChatWords.waitingBehindJob, role)
                    RecordTextView(job, role: role)
                    Phrase(ChatWords.waitingBehindJobEnd, role)
                }
            case .otherWork:
                Phrase(ChatWords.waitingBehindOther, role)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}

/// Lamplighter's reply, perhaps marked as a repeat or as held.
private struct ReplyRowView: View {
    let reply: ReplyRow
    let forms: ReplyForms
    @Environment(\.ground) private var ground

    var body: some View {
        VStack(alignment: .leading, spacing: Space.related) {
            if reply.maybeRepeat {
                Phrase(ChatWords.maybeRepeat, TextRole.chatReplyMark.on(ground))
            }
            Reply {
                MarkedTextView(
                    reply: reply.text, blocks: forms.blocks(of: reply),
                    roles: ReplyRoles.chatReply.on(ground), outsideLabel: ShellWords.fromOutside)
            }
            .task(id: reply.text) { await forms.parse(reply) }
            if reply.held {
                Phrase(ChatWords.held, TextRole.note.on(ground))
            }
        }
    }
}

/// The service's notice, with what the owner can do about how the chat's
/// newest run ended.
private struct NoticeRowView: View {
    let notice: NoticeRow
    let session: SessionId
    let chat: OpenChat
    let context: ScreenContext
    @Environment(\.ground) private var ground

    var body: some View {
        Notice {
            MarkedTextView(
                notice.text, role: TextRole.notice.on(ground),
                outsideLabel: ShellWords.fromOutside)
        } actions: {
            switch notice.ending {
            case .stopped(let run, let undo)?:
                Button(ChatWords.carryOn.text) { Task { await chat.carryOn() } }
                    .buttonStyle(.canvas(.ink, height: .small))
                    .disabled(chat.sends == nil)
                if let undo, context.opens(.undoPlan(session, run)) {
                    Button {
                        context.navigation.open(.undoPlan(session, run))
                    } label: {
                        IconWords(icon: .undo, words: ChatWords.undoThe(undo))
                    }
                    .buttonStyle(.canvas(.line, height: .small))
                }
                Button(ChatWords.leaveIt.text) { chat.leave(run) }
                    .buttonStyle(.canvas(.line, height: .small))
            case .capReached(let run)?:
                if context.opens(.settings(.usage)) {
                    Button(ChatWords.raiseTheCap.text) {
                        context.navigation.open(.settings(.usage))
                    }
                    .buttonStyle(.canvas(.line, height: .small))
                }
                if let again = chat.carryOnHere {
                    Button(ChatWords.carryOnHere.text) {
                        Task { await chat.carryOnOnThisMac(run) }
                    }
                    .buttonStyle(.canvas(.line, height: .small))
                    .disabled(!again.state.isAtAnEnd)
                }
            case .noAnswer(let ended)?:
                NoAnswerActions(ended: ended, chat: chat, context: context)
            case nil:
                EmptyView()
            }
        }
    }
}

/// The quiet line under a run that ended: its verdict, what it changed, the
/// skills it used, then what can be done with it: copy its reply, open its
/// details, undo it.
private struct RunLineView: View {
    let line: RunLine
    let session: SessionId
    let forms: ReplyForms
    let context: ScreenContext
    @Environment(\.ground) private var ground

    var body: some View {
        ProofLine(dot, line.verdict) {
            ForEach(line.facts.indices, id: \.self) { index in
                let fact = line.facts[index]
                if fact.standsOut {
                    Phrase(fact.words, TextRole.chatWarning.on(ground))
                } else {
                    Text(verbatim: fact.words.text)
                }
            }
            if let model = line.tookOver {
                HStack(spacing: 0) {
                    Text(verbatim: ChatWords.answeredBy.text)
                    RecordTextView(
                        context.source.loader.modelName(model), role: TextRole.chatLine.on(ground))
                }
            }
            ForEach(line.skills, id: \.rawValue) { skill in
                HStack(spacing: 0) {
                    Text(verbatim: ChatWords.used.text)
                    ChatLink(record: RecordText(skill.rawValue)) {
                        context.navigation.open(.skill(skill))
                    }
                    .disabled(!context.opens(.skill(skill)))
                }
            }
            if let reply = line.reply {
                ReplyCopy(reply: reply, forms: forms)
            }
            if context.opens(.runDetails(session, line.run)) {
                ChatLink(ChatWords.details) {
                    context.navigation.openChatPanel(.runDetails(session, line.run))
                }
            }
            if line.canUndo, context.opens(.undoPlan(session, line.run)) {
                ChatLink(ChatWords.undo) { context.navigation.open(.undoPlan(session, line.run)) }
            }
        }
        // The canvas draws the line closer to the reply above it.
        .padding(.top, -14)
    }

    private var dot: DotKind { line.look.dot }
}

/// "Copy" for the reply above the line: the reply as plain text, its marks
/// taken out, so it pastes into a note as it reads. Its menu adds "Copy as
/// Markdown", the reply as the model wrote it.
private struct ReplyCopy: View {
    let reply: ReplyRow
    let forms: ReplyForms
    @Environment(\.ground) private var ground

    var body: some View {
        CopyButton(text: { plain }) { icon, words in
            Phrase(words, TextRole.link.on(ground), icon: icon)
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

/// The steps of a run at work: the model calls done, quiet, and the one at
/// work with its halo.
private struct StepsAtWorkView: View {
    let steps: StepsAtWork
    let context: ScreenContext
    @Environment(\.ground) private var ground

    var body: some View {
        VStack(alignment: .leading, spacing: Space.related) {
            ForEach(steps.done.indices, id: \.self) { index in
                HStack(spacing: Space.blocks) {
                    Dot(.idle, size: .size6)
                    StepLineView(line: steps.done[index], role: TextRole.chatStepDone.on(ground))
                }
            }
            if let now = steps.now {
                HStack(spacing: Space.blocks) {
                    Circle()
                        .fill(ground == .night ? Palette.ntext : Palette.ink)
                        .frame(width: 6, height: 6)
                        .background { Circle().fill(Palette.nowHalo).frame(width: 14, height: 14) }
                        .accessibilityHidden(true)
                    StepLineView(line: now, role: TextRole.chatStepNow.on(ground))
                }
            }
            if let working = steps.working {
                WorkingView(working: working, context: context)
            }
        }
    }
}

/// One line of a list of steps: its words, what it touched, and what came
/// of it.
struct StepLineView: View {
    let line: StepLine
    let role: TextRole

    var body: some View {
        HStack(spacing: 0) {
            switch line.lead {
            case .words(let words): Phrase(words, role)
            case .tool(let tool): RecordTextView(tool, role: role)
            }
            if let target = line.target {
                Phrase(" ", role)
                MarkedTextView(inRow: target, role: role, outsideLabel: ShellWords.fromOutside)
            }
            if let tail = line.tail {
                Phrase(tail, role)
            }
        }
        .lineLimit(1)
    }
}

/// A line across the chat, with the service's or the app's words in the
/// middle.
private struct ChatDivider<Content: View>: View {
    @ViewBuilder let words: Content
    @Environment(\.ground) private var ground

    var body: some View {
        HStack(spacing: Space.inCard) {
            rule
            words.multilineTextAlignment(.center).frame(maxWidth: 520)
            rule
        }
    }

    private var rule: some View {
        Rectangle()
            .fill(ground == .night ? Palette.nline : Palette.line)
            .frame(height: 1)
            .frame(maxWidth: .infinity)
    }
}

/// One line for what was allowed or asked and is over.
private struct AskedRowView: View {
    let asked: AskedRow
    @Environment(\.ground) private var ground

    var body: some View {
        AskedLine {
            switch asked.title {
            case .step(let line): StepLineView(line: line, role: TextRole.askedTitle.on(ground))
            case .question(let heading):
                QuestionHeadingView(
                    heading: heading, role: TextRole.askedTitle.on(ground), inRow: true)
            }
        } how: {
            switch asked.how {
            case .rule(let reason):
                MarkedTextView(
                    inRow: reason, role: TextRole.askedHow.on(ground),
                    outsideLabel: ShellWords.fromOutside)
            case .ended(let words): Phrase(words, TextRole.askedHow.on(ground))
            }
        }
    }
}

/// A link in a chat, in the night colours on the dark ground.
struct ChatLink: View {
    private let label: ChatLinkLabel
    let action: () -> Void
    @Environment(\.ground) private var ground

    /// A link of the app's words.
    init(_ words: AppWords, action: @escaping () -> Void) {
        label = .words(words)
        self.action = action
    }

    /// A link of a record's name, such as a skill's.
    init(record: RecordText, action: @escaping () -> Void) {
        label = .record(record)
        self.action = action
    }

    var body: some View {
        Button(action: action) {
            switch label {
            case .words(let words): Phrase(words, TextRole.link.on(ground))
            case .record(let record): RecordTextView(record, role: TextRole.link.on(ground))
            }
        }
        .buttonStyle(.press(.link))
        .accessibilityAddTraits(.isLink)
    }
}

private enum ChatLinkLabel {
    case words(AppWords)
    case record(RecordText)
}
