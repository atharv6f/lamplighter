// One row of a chat: the owner's message with where it is, the reply, the
// service's notice with what the owner can do about how a run ended, the
// quiet line under a run, a run's steps, the line of a run at work, a line
// across the chat, and a question that ended. An item another area draws
// goes to that area's part.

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
            if let edit = chat.edit, edit.message.rawValue == message.id {
                MessageEditBox(edit: edit, chat: chat, context: context)
            } else {
                MessageRowView(message: message, chat: chat, context: context)
                    .environment(\.chatMessage, message)
            }
        case .comment(let comment):
            CommentRowView(
                row: comment, session: session, comments: chat.comments, context: context)
        case .reply(let reply):
            ReplyRowView(reply: reply, forms: chat.replyForms)
        case .notice(let notice):
            NoticeRowView(notice: notice, session: session, chat: chat, context: context)
        case .runLine(let line):
            RunLineView(line: line, session: session, forms: chat.replyForms, context: context)
        case .work(let work):
            WorkRowView(work: work, session: session, context: context)
        case .working(let working):
            WorkingView(working: working, context: context)
        case .divider(_, let words):
            ChatDivider {
                MarkedTextView(
                    words, role: TextRole.chatLine.on(ground),
                    outsideLabel: ShellWords.fromOutside)
            }
        case .undone(_, let words):
            ChatDivider { Phrase(words, TextRole.chatLine.on(ground)) }
        case .connected(_, let line):
            ChatDivider { MemoryLineText(line, role: TextRole.chatLine.on(ground)) }
        case .asked(let asked):
            AskedRowView(asked: asked)
        case .handed(let handed):
            HandedRowView(handed: handed)
        case .handedOn(let item):
            PartsHost(kind: .chatItem, plugged: parts, context: context)
                .environment(\.chatItem, item)
        case .ownPages(let pages):
            OwnPagesView(pages: pages, context: context)
        case .keepGoing(let offer):
            KeepGoingView(offer: offer, session: session, sends: chat.sends, context: context)
        }
    }
}

/// The owner's message on the right, and under it where it is while it is
/// not yet simply saved.
private struct MessageRowView: View {
    let message: MessageRow
    let chat: OpenChat
    let context: ScreenContext
    /// The message's controls show while the pointer or the keyboard is on
    /// it, so a chat at rest has none.
    @State private var pointed = false
    @Environment(\.chatParts) private var parts
    @Environment(\.ground) private var ground

    var body: some View {
        if message.moment == .saved {
            VStack(alignment: .trailing, spacing: 0) {
                words
                MessageTools(message: message, chat: chat, pointed: pointed)
            }
            .frame(maxWidth: .infinity, alignment: .trailing)
            .contentShape(Rectangle())
            .onHover { pointed = $0 }
            // The controls stand in the space the next row leaves above it,
            // so a message with none showing is as far from its answer.
            .padding(.bottom, message.versions == nil ? -MessageTools.height : -Space.blocks)
        } else {
            words
        }
    }

    private var words: some View {
        VStack(alignment: .trailing, spacing: Space.related) {
            if !message.links.isEmpty {
                MessageLinks(links: message.links, session: chat.session, context: context)
            }
            if !message.images.isEmpty {
                MessageImages(
                    images: message.images, box: CGSize(width: 320, height: 240),
                    side: .trailing, files: context.source.imageFiles)
            }
            if !message.files.isEmpty {
                MessageFiles(shown: message.files, files: context.source.imageFiles)
            }
            if message.hasWords {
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
            }
            if let about = message.about {
                aboutLine(about)
            }
            moment
        }
        .frame(maxWidth: .infinity, alignment: .trailing)
    }

    /// What was open where the owner typed it, pressed to go back there.
    private func aboutLine(_ about: PageThing) -> some View {
        let open = { context.navigation.open(about.page) }
        return HStack(spacing: 0) {
            switch about {
            case .job(let id):
                Phrase(ChatWords.aboutJob, TextRole.note.on(ground))
                ChatLink(record: RecordText(id.rawValue), role: .chatRunLink, action: open)
            case .fact:
                ChatLink(ChatWords.aboutFact, role: .chatRunLink, action: open)
            case .skill(let name):
                Phrase(ChatWords.used, TextRole.note.on(ground))
                ChatLink(record: RecordText(name.rawValue), role: .chatRunLink, action: open)
            }
        }
        .disabled(!context.opens(about.page))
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
        // As far from the message as any other row, with the space the
        // message already leaves above it.
        .padding(.top, Space.cards - Space.related)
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
                changeTheLimit
                if let again = chat.carryOnHere {
                    Button(ChatWords.carryOnHere.text) {
                        Task { await chat.carryOnOnThisMac(run) }
                    }
                    .buttonStyle(.canvas(.line, height: .small))
                    .disabled(!again.state.isAtAnEnd)
                }
            case .runLimitReached?:
                changeTheLimit
            case .noAnswer?, nil:
                EmptyView()
            }
        }
    }

    @ViewBuilder private var changeTheLimit: some View {
        if context.opens(.settings(.usage)) {
            Button(ChatWords.changeLimit.text) { context.navigation.open(.settings(.usage)) }
                .buttonStyle(.canvas(.line, height: .small))
        }
    }
}

/// The quiet line under a run that ended: its verdict, what it changed, the
/// skills it used, then what can be done with it: copy its reply, open its
/// details, undo it. Under it, why, when the owner should look.
private struct RunLineView: View {
    let line: RunLine
    let session: SessionId
    let forms: ReplyForms
    let context: ScreenContext
    /// The undo of each of its changes, where each may have a line.
    @State private var undo: RunUndo?
    @Environment(\.ground) private var ground

    init(line: RunLine, session: SessionId, forms: ReplyForms, context: ScreenContext) {
        self.line = line
        self.session = session
        self.forms = forms
        self.context = context
        _undo = State(
            initialValue: context.acts.map {
                RunUndo(session: session, run: line.run, loader: context.source.loader, acts: $0)
            })
    }

    /// The undo, while each change has a line of its own.
    private var listed: RunUndo? {
        guard line.listsUndo, let undo, !undo.lines.isEmpty,
            context.opens(.undoPlan(session, line.run))
        else { return nil }
        return undo
    }

    var body: some View {
        VStack(alignment: .leading, spacing: Space.inControl) {
            // As high as a row of small controls, so what can be pressed has
            // room and the line stands clear of the reply.
            quietLine.frame(minHeight: 28)
            if let note = line.note { ResultReasonView(reason: note) }
            if let listed {
                RunUndoLines(
                    undo: listed, zone: context.zone,
                    today: ownerDay(context.now(), in: context.zone),
                    open: { context.navigation.open($0) },
                    openPlan: { context.navigation.open(.undoPlan(session, line.run)) })
            }
        }
        .task(id: line.listsUndo) {
            guard line.listsUndo, let undo, context.opens(.undoPlan(session, line.run)) else {
                return
            }
            await context.source.loader.holdUntilCancelled(Calls.undoPlan, undo.plan)
        }
        // An undo changed what is left to put back.
        .onChange(of: line.undone) {
            guard let undo else { return }
            Task { await context.source.loader.tryAgain(Calls.undoPlan, undo.plan) }
        }
    }

    private var quietLine: some View {
        ProofLine(line.result.map { (kind: $0.look.dot, words: $0.words) }) {
            WorkPartsView(parts: line.changed, role: .chatChanged)
            if let undone = line.undone {
                Text(verbatim: undone.text)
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
                    ChatLink(record: RecordText(skill.rawValue), role: .chatRunLink) {
                        context.navigation.open(.skill(skill))
                    }
                    .disabled(!context.opens(.skill(skill)))
                }
            }
            if let reply = line.reply {
                ReplyCopy(reply: reply, forms: forms)
            }
            if context.opens(.runDetails(session, line.run)) {
                ChatLink(ChatWords.details, icon: .details, role: .chatRunLink) {
                    context.navigation.openChatPanel(.runDetails(session, line.run))
                }
            }
            if line.canUndo, listed == nil, context.opens(.undoPlan(session, line.run)) {
                ChatLink(ChatWords.undo, icon: .undo, role: .chatRunLink) {
                    context.navigation.open(.undoPlan(session, line.run))
                }
            }
        }
    }
}

/// Each change of a run, with its own Undo: "Changed notes.md. Undo", or "New
/// chats use Qwen4 35B, on this Mac. Open Undo".
private struct RunUndoLines: View {
    let undo: RunUndo
    let zone: DrawingZone
    /// The owner's day now, from which a reminder's day is told.
    let today: Day
    /// Opens the page a change is on.
    let open: (Route) -> Void
    /// Opens the run's plan, for a change with no plain way back any more.
    let openPlan: () -> Void
    @Environment(\.ground) private var ground

    var body: some View {
        ForEach(undo.lines) { line in
            HStack(alignment: .firstTextBaseline, spacing: Space.related) {
                if let did = line.did { Phrase(did, TextRole.chatLine.on(ground)) }
                MarkedTextView(
                    inRow: line.target, role: TextRole.chatLine.on(ground),
                    outsideLabel: ShellWords.fromOutside)
                if let reminder = line.reminder {
                    Phrase(reminderWhen(reminder, today: today), TextRole.chatLine.on(ground))
                }
                if let page = line.page {
                    ChatLink(OwnPageWords.open, role: .chatRunLink) { open(page) }
                }
                if line.canUndo {
                    ChatLink(ChatWords.undo, icon: .undo, role: .chatRunLink) {
                        Task { if await !undo.undo(line.id) { openPlan() } }
                    }
                    .disabled(!undo.takesPress)
                }
            }
        }
        if let pressed = undo.pressed, let apply = pressed.apply {
            ChatUndoAfter(undo: pressed, apply: apply, zone: zone)
        }
    }
}

/// Why a run's result reads as it does: the app's own sentence, or what the
/// check saw first.
struct ResultReasonView: View {
    let reason: ResultReason
    @Environment(\.ground) private var ground

    var body: some View {
        let role = TextRole.chatDetailText.on(ground)
        switch reason {
        case .words(let words):
            Phrase(words, role)
        case .evidence(let evidence):
            MarkedTextView(evidence, role: role, outsideLabel: ShellWords.fromOutside)
        }
    }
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
            Phrase(words, TextRole.chatRunLink.on(ground), icon: icon)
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

/// A line across the chat, with the service's or the app's words in the
/// middle.
private struct ChatDivider<Content: View>: View {
    @ViewBuilder let words: Content
    @Environment(\.ground) private var ground

    var body: some View {
        HStack(spacing: Space.inCard) {
            rule
            // The words take the room they need, and the rules what is left.
            words.multilineTextAlignment(.center).layoutPriority(1)
            rule
        }
    }

    private var rule: some View {
        Rectangle()
            .fill(ground == .night ? Palette.nline : Palette.line)
            .frame(height: 1)
            .frame(minWidth: Space.page, maxWidth: .infinity)
    }
}

/// One line for a question that ended.
private struct AskedRowView: View {
    let asked: AskedRow
    @Environment(\.ground) private var ground

    var body: some View {
        AskedLine {
            QuestionHeadingView(
                heading: asked.title, role: TextRole.askedTitle.on(ground), inRow: true)
        } how: {
            Phrase(asked.how, TextRole.askedHow.on(ground))
        }
    }
}

/// A link in a chat, in the night colours on the dark ground.
struct ChatLink: View {
    private let label: ChatLinkLabel
    private let icon: Icon?
    private let role: TextRole
    let action: () -> Void
    @Environment(\.ground) private var ground

    /// A link of the app's words, after an icon when one is given.
    init(
        _ words: AppWords, icon: Icon? = nil, role: TextRole = .link,
        action: @escaping () -> Void
    ) {
        label = .words(words)
        self.icon = icon
        self.role = role
        self.action = action
    }

    /// A link of a record's name, such as a skill's.
    init(record: RecordText, role: TextRole = .link, action: @escaping () -> Void) {
        label = .record(record)
        icon = nil
        self.role = role
        self.action = action
    }

    var body: some View {
        Button(action: action) {
            switch label {
            case .words(let words): Phrase(words, role.on(ground), icon: icon)
            case .record(let record): RecordTextView(record, role: role.on(ground))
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
