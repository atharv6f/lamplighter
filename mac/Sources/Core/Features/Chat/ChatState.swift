// What the chat page draws, worked out from the store, the reads of its
// timeline and the owner's sends on their way. The page is one chat in one
// of its states; its rows are worked out in the file beside this one.

import LinkRecords
import Words

/// The chat page.
public enum ChatPage: Sendable, Equatable {
    /// The chat or its newest page is being read.
    case reading
    /// A read failed.
    case failed(ReadFailure)
    /// The chat as it is.
    case shown(ChatState)
}

/// A chat as its page draws it.
public struct ChatState: Sendable, Equatable {
    /// The chat.
    public let session: SessionId
    /// Its name.
    public let title: SideChatName
    /// The quiet words beside the title.
    public let note: AppWords?
    /// The rows, oldest first.
    public let rows: [ChatRow]
    /// The notice that a model gave the newest run no answer. It is said over
    /// the composer with what the owner can do, and is no row until then.
    public internal(set) var stuck: NoticeRow? = nil
    /// Whether older items can be read above the first row.
    public let earlier: Bool
    /// Whether these are the rows of an earlier version of the chat, which
    /// the owner only reads: it went on from a message they changed since.
    public internal(set) var isEarlierVersion = false
    /// Whether older items must be read before it is known what comes before
    /// a changed message.
    public internal(set) var missesReplaced = false
    /// The composer.
    public let composer: ChatComposer
    /// The stretch read around a search hit, or nil for the newest stretch,
    /// which the stream keeps current.
    public internal(set) var stretch: ChatStretch? = nil

    /// The rows after a message, which go once a changed one stands in for
    /// it.
    public func rows(after message: ItemId) -> Set<String> {
        guard let place = rows.firstIndex(where: { $0.shows(message) }) else { return [] }
        return Set(rows[(place + 1)...].map(\.id))
    }
}

/// A stretch of a chat read around one of its items, as a search hit opens
/// it. The stream adds nothing to it: live items go to the newest stretch.
public struct ChatStretch: Sendable, Equatable {
    /// The row that shows the item found, to bring into view. Nil when no
    /// row shows it.
    public let found: String?
}

/// What a stretch's page brings into view as it opens.
public enum ChatFoundPlace: Hashable, Sendable {
    /// The part of the found reply that holds the word the search found.
    case word(row: String)
    /// The found row, from its top, so a long one shows where it starts.
    case row(String)
}

extension ChatState {
    /// The row of a stretch that shows what the search found: the found
    /// item's own, or, when that is a reply whose words before a step hold
    /// the word, the row of those, which may be the row of the steps. The
    /// search finds a reply by all of its words, and the reply's row holds only
    /// the last of them.
    public func foundRow(word: String?) -> String? {
        guard let found = stretch?.found else { return nil }
        func holds(_ words: MarkedText, _ word: String) -> Bool {
            !placesOfWord(word, in: words.text).isEmpty
        }
        guard let word, case .reply(let reply)? = rows.first(where: { $0.id == found }),
            !holds(reply.text, word)
        else { return found }
        let words = rows.first { row in
            switch row {
            case .reply(let words):
                return words.beforeStep && words.run == reply.run && holds(words.text, word)
            case .work(let work):
                return work.run == reply.run
                    && work.groups.contains { $0.said.map { holds($0, word) } ?? false }
            default: return false
            }
        }
        return words?.id ?? found
    }
}

/// What the page of a stretch brings into view: the part of the found reply
/// that holds the word, once the reply is drawn in its forms and one of its
/// blocks holds the word, or else the found row. Nil for the newest
/// stretch, and for a stretch whose found item no row shows.
@MainActor public func chatFoundPlace(_ state: ChatState, word: String?, forms: ReplyForms)
    -> ChatFoundPlace?
{
    guard let found = state.foundRow(word: word) else { return nil }
    // Only the model's words are drawn in their forms, as the reply's row
    // draws them.
    guard let word, case .reply(let reply)? = state.rows.first(where: { $0.id == found }),
        reply.text.source == .model, let blocks = forms.blocks(of: reply),
        replyParts(blocks, settingApart: word).found != nil
    else { return .row(found) }
    return .word(row: found)
}

/// The chat's composer.
public struct ChatComposer: Sendable, Equatable {
    /// The words in it while it is empty.
    public let prompt: AppWords
    /// The run that "Stop" stops, while one works.
    public let stops: RunId?
}

/// What the chat page is worked out from, besides the store.
public struct ChatInputs: Sendable, Equatable {
    /// The chat.
    let session: SessionId
    /// The read of the chat itself, and of its newest page.
    let sessionRead: ReadState<InTheStore>
    let timelineRead: ReadState<InTheStore>
    /// The rows of the owner's sends on their way.
    let sends: [MessageRow]
    /// The runs whose ending the owner chose to leave as it is.
    let leftAlone: Set<RunId>
    /// The message whose version of the chat the owner looks at. Nil for the
    /// newest.
    let version: ItemId?
    /// Whether the chat waits for its model to download.
    let waitsForModel: Bool
    /// The owner's comments on artifacts in this chat.
    let comments: [CommentRow]

    /// Gathers the inputs.
    public init(
        session: SessionId, sessionRead: ReadState<InTheStore>,
        timelineRead: ReadState<InTheStore>, sends: [MessageRow], leftAlone: Set<RunId>,
        waitsForModel: Bool = false, version: ItemId? = nil, comments: [CommentRow] = []
    ) {
        self.comments = comments
        self.version = version
        self.session = session
        self.sessionRead = sessionRead
        self.timelineRead = timelineRead
        self.sends = sends
        self.leftAlone = leftAlone
        self.waitsForModel = waitsForModel
    }
}

/// The chat page, from the store. The chat is drawn once the store holds
/// it and its timeline's newest page; until then the page is reading, or
/// says which read failed.
@MainActor public func chatPage(_ inputs: ChatInputs, store: Store) -> ChatPage {
    guard let session = store.sessions[inputs.session],
        let timeline = store.timelines[inputs.session], timeline.loaded
    else {
        if case .failed(let failure) = inputs.sessionRead { return .failed(failure) }
        if case .failed(let failure) = inputs.timelineRead { return .failed(failure) }
        return .reading
    }
    let versions = ChatVersions(timeline.items)
    // A message still in the inbox after the timeline has it is drawn from
    // the timeline.
    let waiting = store.waiting.filter { $0.session.id == session.id }.map(\.message)
        .filter { !versions.hold($0.id) }
    let onTheirWay = inputs.sends.compactMap(\.replaces) + waiting.compactMap(\.standsInFor)
    let shown =
        inputs.version.map(versions.version(holding:)) ?? versions.newest(onTheirWay: onTheirWay)
    let isNewest = !shown.isEarlier
    var rows = chatRows(
        ChatRowsInput(
            items: shown.items, waiting: isNewest ? waiting : [],
            sends: isNewest ? inputs.sends : [], runs: store.runs, session: session,
            ahead: workAhead(of: session, store: store),
            leftAlone: inputs.leftAlone, holdsStart: timeline.earlier == nil,
            writing: store.writing.calls[session.id], thinking: store.thinking.calls[session.id],
            waitsForModel: inputs.waitsForModel,
            chats: chatsRead(in: shown.items, of: session, store: store)))
    let changeable = isNewest ? changeableMessages(shown.items, runs: store.runs) : []
    for index in rows.indices {
        switch rows[index] {
        case .message(var message):
            let id = ItemId(rawValue: message.id)
            message.versions = versions.versions(of: id)
            message.canChange = changeable.contains(id)
            rows[index] = .message(message)
        case .runLine(var line) where line.run == session.run:
            line.tryAgain = messageToTryAgain(
                line, in: session, items: shown.items, changeable: changeable)
            rows[index] = .runLine(line)
        default: continue
        }
    }
    let stuck = takeStuck(from: &rows)
    if isNewest {
        rows = withComments(
            inputs.comments, in: rows, times: messageTimes(shown.items, waiting),
            holdsStart: timeline.earlier == nil)
    }
    return .shown(
        ChatState(
            session: session.id, title: chatTitle(session),
            note: headNote(session),
            rows: rows, stuck: stuck,
            earlier: timeline.earlier != nil, isEarlierVersion: shown.isEarlier,
            missesReplaced: shown.missesReplaced,
            composer: composer(session, waitsForModel: inputs.waitsForModel)))
}

/// When each message was written, by its row's id.
private func messageTimes(_ items: [Item], _ waiting: [MessageItem]) -> [String: Time] {
    let saved = items.compactMap { item -> MessageItem? in
        if case .message(let message) = item { message } else { nil }
    }
    return Dictionary(
        (saved + waiting).map { ("message:" + $0.id.rawValue, $0.at) },
        uniquingKeysWith: { first, _ in first })
}

/// Takes the notice of a run that got no answer out of the rows. Only the
/// newest run's has a choice for the owner, so there is one at most. Once the
/// owner leaves it, or sends another message, it is a row like any other.
private func takeStuck(from rows: inout [ChatRow]) -> NoticeRow? {
    for (index, row) in rows.enumerated() {
        if case .notice(let notice) = row, case .noAnswer? = notice.ending {
            rows.remove(at: index)
            return notice
        }
    }
    return nil
}

/// The chat page as a stretch read around one item. It is drawn once the
/// store holds the chat and the stretch has arrived; the owner's sends and
/// the waiting messages belong to the newest stretch and are left out.
@MainActor public func chatStretchPage(
    _ inputs: ChatInputs, around item: ItemId, read: ReadState<SessionTimelineReturns>,
    store: Store
) -> ChatPage {
    guard let session = store.sessions[inputs.session], case .loaded(let page) = read else {
        if case .failed(let failure) = inputs.sessionRead { return .failed(failure) }
        if case .failed(let failure) = read { return .failed(failure) }
        return .reading
    }
    // The store's runs are kept current by the stream; the stretch's own
    // fill in the runs the store does not hold.
    let told = Dictionary(page.runs.map { ($0.id, $0) }, uniquingKeysWith: { first, _ in first })
    // The item is read in the version of the chat that held it, and with none
    // of the arrows: they are on the chat's own page.
    let shown = ChatVersions(page.items).version(holding: item)
    let rows = chatRows(
        ChatRowsInput(
            items: shown.items, waiting: [], sends: [],
            runs: told.merging(store.runs) { _, held in held }, session: session, ahead: nil,
            leftAlone: inputs.leftAlone, holdsStart: page.earlier == nil,
            waitsForModel: inputs.waitsForModel,
            chats: chatsRead(in: shown.items, of: session, store: store)))
    var state = ChatState(
        session: session.id, title: chatTitle(session),
        note: headNote(session),
        rows: rows, earlier: false,
        isEarlierVersion: shown.isEarlier,
        composer: composer(session, waitsForModel: inputs.waitsForModel))
    state.stretch = ChatStretch(found: rows.first { $0.shows(item) }?.id)
    return .shown(state)
}

/// The one note beside the title, the first that holds: outside text read,
/// begun on the phone. What the chat does now, such as work or wait, is not
/// said here, as the page itself shows it.
private func headNote(_ session: Session) -> AppWords? {
    if session.readOutside { return ChatWords.readOutside }
    return session.beganOn == .phone ? ChatWords.beganOnPhone : nil
}

/// The most characters of a chat's first words in its page's title. The
/// message itself stands right under it.
private let titleCharacters = 40

/// The chat's name over its page, with only a few of its first words when it
/// has no other name.
private func chatTitle(_ session: Session) -> SideChatName {
    guard case .firstWords = chatName(session), let words = session.firstWords else {
        return chatName(session)
    }
    return .firstWords(firstWords(of: asChatText(words), within: titleCharacters))
}

/// What the chat's waiting message waits behind: nil when nothing is ahead
/// of it, the job at work when one is, other work otherwise.
@MainActor private func workAhead(of session: Session, store: Store) -> WorkAhead? {
    let place = store.placesInLine[session.id] ?? 0
    guard session.state == .waiting || place > 0 else { return nil }
    let job = store.status?.working.first { $0.session != session.id && $0.job != nil }?.job
    guard let job else { return .otherWork }
    return .job(RecordText(job.job.rawValue))
}

private func composer(_ session: Session, waitsForModel: Bool) -> ChatComposer {
    // A run that waits for a sign-in is still "working" to the service.
    let waits = waitsForModel || session.signInWait != nil
    return switch session.state {
    case .working where !waits:
        ChatComposer(prompt: ChatWords.workingPrompt, stops: session.run)
    case .asking:
        ChatComposer(prompt: ChatWords.askingPrompt, stops: session.run)
    case .working:
        ChatComposer(prompt: ChatWords.waitingPrompt, stops: session.run)
    case .waiting, .kept:
        ChatComposer(prompt: ChatWords.waitingPrompt, stops: nil)
    default:
        ChatComposer(prompt: ChatWords.replyPrompt, stops: nil)
    }
}
