// One row of a chat: the owner's message with where it is, the reply, the
// service's notice with what the owner can do about how a run ended, what
// stands under a run's answer, a run's steps, the line of a run at work, a line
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
    /// The row it stands under, if any.
    let above: ChatRow?
    let session: SessionId
    let chat: OpenChat
    let context: ScreenContext
    @Environment(\.chatParts) private var parts
    @Environment(\.ground) private var ground

    var body: some View {
        // The controls under a message have room of their own around them, so
        // the next row starts closer to them. The room is taken here and not
        // under the controls: with no next row, their lower edge was cut off.
        drawn.padding(.top, standsUnderControls ? -Space.blocks : 0)
    }

    private var standsUnderControls: Bool {
        guard case .message(let message)? = above else { return false }
        return message.moment == .saved && chat.edit?.message.rawValue != message.id
    }

    @ViewBuilder private var drawn: some View {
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
            ReplyRowView(
                reply: reply, forms: chat.replyForms,
                live: context.source.store.writing.text(of: session))
        case .notice(let notice):
            NoticeRowView(notice: notice, session: session, chat: chat, context: context)
        case .runLine(let line):
            AnswerFoot(line: line, chat: chat, context: context)
        case .artifact(let artifact):
            ArtifactCard(row: artifact, session: session, context: context)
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
        case .use(let item):
            UseCardView(card: useCard(item), context: context)
        case .handedOn(let item):
            PartsHost(kind: .chatItem, plugged: parts, context: context)
                .environment(\.chatItem, item)
        case .ownPages(let pages):
            OwnPagesView(pages: pages, chat: chat, context: context)
        case .keepGoing(let offer):
            KeepGoingView(offer: offer, session: session, sends: chat.sends, context: context)
        case .keptJob(let kept):
            KeptJobView(kept: kept, context: context)
        case .keptCheck(let kept):
            CheckRowView(check: kept.job, asks: kept.isLast, context: context)
        case .changedJob(let changed):
            ChangedJobView(changed: changed, context: context)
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
        if message.moment == .saved {
            VStack(alignment: .trailing, spacing: 0) {
                words
                MessageTools(message: message, chat: chat)
            }
            .frame(maxWidth: .infinity, alignment: .trailing)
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
                OwnerMessage(isRead: isRead) { said }
            }
            if let about = message.about {
                aboutLine(about)
            }
            moment
        }
        .frame(maxWidth: .infinity, alignment: .trailing)
    }

    /// What the owner said, under what they were asked when it answers that.
    private var said: some View {
        VStack(alignment: .leading, spacing: Space.inControl) {
            if let asked = message.asked {
                MarkedTextView(
                    asked, role: TextRole.itemDetail.on(ground),
                    outsideLabel: ShellWords.fromOutside)
            }
            ForEach(Array(message.said.enumerated()), id: \.offset) { _, words in
                switch words {
                case .saved(let text):
                    MarkedTextView(
                        text, role: TextRole.chatMessage.on(ground),
                        outsideLabel: ShellWords.fromOutside)
                case .typed(let text):
                    RecordTextView(text, role: TextRole.chatMessage.on(ground))
                }
            }
        }
    }

    /// What was open where the owner typed it, pressed to go back there.
    private func aboutLine(_ about: PageThing) -> some View {
        let open = { context.navigation.open(about.page) }
        return HStack(spacing: 0) {
            switch about {
            case .job(let id):
                Phrase(ChatWords.aboutJob, TextRole.note.on(ground))
                ChatLink(record: jobsName(id), role: .chatRunLink, action: open)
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
                waitingTools(sendNow: nil)
            }
        case .next(let run):
            Phrase(ChatWords.next, note)
            waitingTools(sendNow: run)
        case .kept:
            Phrase(ChatWords.kept, note)
            PartsHost(kind: .chatRowControl, plugged: parts, context: context)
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

    @ViewBuilder private func waitingTools(sendNow run: RunId?) -> some View {
        if message.canTakeBack, context.offersTakeBack {
            WaitingMessageTools(
                message: ItemId(rawValue: message.id), chat: chat, run: run, context: context)
        }
    }

    /// Whether a run has read it.
    private var isRead: Bool {
        switch message.moment {
        case .waiting, .next, .kept: false
        default: true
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
    /// The text the run was writing, whose forms are this reply's until its
    /// own are read, so a long one is not drawn plain in between.
    let live: LiveText?
    @Environment(\.ground) private var ground

    var body: some View {
        VStack(alignment: .leading, spacing: Space.related) {
            if reply.maybeRepeat {
                Phrase(ChatWords.maybeRepeat, TextRole.chatReplyMark.on(ground))
            }
            Reply {
                MarkedTextView(
                    reply: reply.text,
                    blocks: forms.blocks(of: reply) ?? live?.forms.blocks(of: reply.text),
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
        if context.opens(.settings(.usageLimits)) {
            Button(ChatWords.changeLimit.text) { context.navigation.open(.settings(.usageLimits)) }
                .buttonStyle(.canvas(.line, height: .small))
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
