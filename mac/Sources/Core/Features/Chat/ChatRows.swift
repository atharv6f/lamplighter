// The rows of a chat, worked out from its timeline: the owner's messages,
// the replies, the service's notices, the steps of a run's work, the line
// under each run, and the items other areas draw.

import LinkRecords
import Words

/// One row of a chat, in the chat's order.
public enum ChatRow: Sendable, Equatable, Identifiable {
    /// A message the owner wrote.
    case message(MessageRow)
    /// A comment the owner wrote on an artifact, with its answer.
    case comment(CommentRow)
    /// Lamplighter's reply.
    case reply(ReplyRow)
    /// The service's own words about a run, never the model's.
    case notice(NoticeRow)
    /// The quiet line under a run that ended.
    case runLine(RunLine)
    /// The card of an artifact a run made or changed, which opens it.
    case artifact(ArtifactRow)
    /// The steps a run made one after another.
    case work(WorkRow)
    /// The line that says a run is at work, with the reply as it is written.
    case working(WorkingNow)
    /// A line across the chat, in the service's words: the run carried on
    /// after a restart, the mode changed.
    case divider(ItemId, MarkedText)
    /// An undo that was done.
    case undone(ItemId, AppWords)
    /// The line that says an app the chat asked for is connected. The service
    /// sends the chat on with a message of its own, which reads as this.
    case connected(ItemId, [MemoryPiece])
    /// One line for a question that ended and whose step the chat does not
    /// hold. Any other says how it ended on its step's line.
    case asked(AskedRow)
    /// Something the owner alone can finish, such as a payment.
    case handed(HandedItem)
    /// A count of the owner's own use, as a card.
    case use(UseItem)
    /// An item another area draws, such as a saved copy.
    case handedOn(Item)
    /// What the run's answer opens of Lamplighter's own pages.
    case ownPages(OwnPagesRow)
    /// The offer to do the same again every week.
    case keepGoing(KeepGoingRow)
    /// A job set up in the chat, which goes on by itself now.
    case keptJob(KeptJobRow)
    /// A check set up in the chat, as it stands now.
    case keptCheck(KeptCheckRow)
    /// A job changed in the chat.
    case changedJob(ChangedJobRow)

    /// The row's id, from the id of what it shows.
    public var id: String {
        switch self {
        case .message(let row): "message:" + row.id
        case .comment(let row): "comment:" + row.id
        case .reply(let row): "reply:" + row.id.rawValue
        case .notice(let row): "notice:" + row.id
        case .runLine(let line): "run:" + line.run.rawValue
        case .artifact(let row):
            "artifact:" + row.id.rawValue + (row.changedBy.map { ":" + $0.id } ?? "")
        case .work(let row): "work:" + row.id.rawValue
        case .working(let working): "working:" + working.run.rawValue
        case .divider(let id, _), .undone(let id, _), .connected(let id, _): "line:" + id.rawValue
        case .asked(let row): "asked:" + row.id.rawValue
        case .handed(let item): "handed:" + item.id.rawValue
        case .use(let item): "use:" + item.id.rawValue
        case .handedOn(let item): "item:" + (item.idText ?? "")
        case .ownPages(let row): "pages:" + row.run.rawValue
        case .keepGoing(let row): "offer:" + row.id.rawValue
        case .keptJob(let row): "kept:" + row.id.rawValue
        case .keptCheck(let row): "check:" + row.id.rawValue
        case .changedJob(let row): "changed:" + row.id.rawValue
        }
    }

    /// Whether this is the row of the item.
    func shows(_ item: ItemId) -> Bool {
        switch self {
        case .message(let row): row.id == item.rawValue
        case .reply(let row): row.id == item
        case .notice(let row): row.id == item.rawValue
        case .divider(let id, _), .undone(let id, _), .connected(let id, _): id == item
        case .asked(let row): row.id == item
        case .handed(let shown): shown.id == item
        case .use(let shown): shown.id == item
        case .handedOn(let shown): shown.idText == item.rawValue
        case .work(let row): row.holds(item)
        case .runLine, .working, .artifact, .comment, .keepGoing, .keptJob, .keptCheck,
            .changedJob, .ownPages:
            false
        }
    }

    /// The outbox row of a reply or notice the service sent, whose receipt
    /// goes once the owner has seen it.
    public var outId: OutId? {
        switch self {
        case .reply(let row): row.outId
        case .notice(let row): row.outId
        default: nil
        }
    }
}

/// How close a row of a chat stands to the row above it.
public enum RowTie: Sendable {
    /// They are two things, such as a question and its answer.
    case apart
    /// They are parts of one answer: its steps, its words, the line under it.
    case sameAnswer
    /// The line of a run at work right under the run's steps, where it reads
    /// as the next step.
    case nextStep
}

extension ChatRow {
    /// How close the row stands to the one above it. Only an answer's own
    /// parts stand closer: whatever a run ended with, the next row starts
    /// something new.
    public func tie(to above: ChatRow?) -> RowTie {
        switch (above, self) {
        case (.work, .working(let working)) where !working.showsText: .nextStep
        case (.work, .work), (.work, .reply), (.work, .notice), (.work, .runLine),
            (.work, .working), (.reply, .work), (.reply, .reply), (.reply, .notice),
            (.reply, .runLine), (.reply, .working), (.notice, .runLine), (.reply, .ownPages),
            (.ownPages, .runLine), (.artifact, .ownPages),
            (.work, .artifact), (.reply, .artifact), (.notice, .artifact),
            (.artifact, .artifact), (.artifact, .notice), (.artifact, .runLine),
            (.artifact, .working):
            .sameAnswer
        default: .apart
        }
    }
}

/// The card of an artifact.
public struct ArtifactRow: Sendable, Equatable {
    /// The artifact.
    public let id: ArtifactId
    /// The title it was made with, when this chat made it. It names one that
    /// is gone.
    public let madeAs: MarkedText?
    /// What changed it, when the card stands under that and not under the run
    /// that made it. Nil on the card of that run, which has a picture.
    public let changedBy: ArtifactChange?
}

/// What changed an artifact that was there already.
public enum ArtifactChange: Sendable, Equatable {
    case run(RunId)
    case comment(CommentId)

    var id: String {
        switch self {
        case .run(let run): run.rawValue
        case .comment(let comment): comment.rawValue
        }
    }
}

/// A reply, with what the service said of how it was sent, or what the model
/// wrote before a step on its way to one.
public struct ReplyRow: Sendable, Equatable {
    /// The reply's id. Words before a step have one made from the step's.
    public let id: ItemId
    /// The reply, in the model's words.
    public let text: MarkedText
    /// The service cannot rule out that it was shown before a kill.
    public let maybeRepeat: Bool
    /// It was held back and not sent on.
    public let held: Bool
    /// Its outbox row, for the receipt once it is seen.
    public let outId: OutId?
    /// The run that gave it.
    public let run: RunId?
    /// Whether it is what the model wrote before a step, and not the reply.
    public let beforeStep: Bool

    /// The run's reply, drawn as these words of it.
    init(_ reply: ReplyItem, words: MarkedText) {
        id = reply.id
        text = asChatText(words)
        maybeRepeat = reply.maybeRepeat
        held = reply.held
        outId = reply.outId
        run = reply.run
        beforeStep = false
    }

    /// What the model asked the owner with ready answers, once that is over:
    /// it then reads as any other words of it do.
    init(asked choice: ChoiceItem) {
        id = choice.id
        text = asChatText(choice.question)
        maybeRepeat = false
        held = false
        outId = nil
        run = choice.run
        beforeStep = false
    }

    /// What the model wrote before the step.
    init(_ words: MarkedText, before step: StepItem) {
        id = ItemId(rawValue: step.id.rawValue + "/said")
        text = asChatText(words)
        maybeRepeat = false
        held = false
        outId = nil
        run = step.run
        beforeStep = true
    }
}

/// The service's words about a run, perhaps with what the owner can do
/// about how it ended.
public struct NoticeRow: Sendable, Equatable {
    /// The notice's item id, or the run's id with what the notice says of it.
    public let id: String
    /// The service's words.
    public let text: MarkedText
    /// What the owner can do, under the notice of how the newest run ended.
    public var ending: EndingChoices?
    /// Its outbox row, for the receipt once it is seen; nil for the lines
    /// the app draws from a run's record, which were never sent.
    public var outId: OutId? = nil
}

/// What the owner can do about how the chat's newest run ended.
public enum EndingChoices: Sendable, Equatable {
    /// It was stopped: carry it on, undo what it did, or leave it. The
    /// count is what can be undone, nil when nothing can.
    case stopped(RunId, undo: Int?)
    /// It stopped at the day's limit: change the limit, or carry on with the
    /// model on this Mac.
    case capReached(RunId)
    /// It stopped at the limit you set for one run: change the limit.
    case runLimitReached
    /// It got no answer from a model. The choices are over the composer.
    case noAnswer(NoAnswer)
}

/// One line for a question that ended.
public struct AskedRow: Sendable, Equatable {
    /// The question's id.
    public let id: ItemId
    /// The question's heading.
    public let title: QuestionHeading
    /// How it ended, in the app's words.
    public let how: AppWords
}

/// What one chat's rows are worked out from.
struct ChatRowsInput: Sendable {
    /// The timeline's items, oldest first.
    let items: [Item]
    /// The chat's messages in the inbox, which have not started a run.
    let waiting: [MessageItem]
    /// The rows of the owner's sends not yet in the service's record.
    let sends: [MessageRow]
    /// The runs the store holds.
    let runs: [RunId: Run]
    /// The session.
    let session: Session
    /// The work ahead of the chat's waiting message, when another session
    /// is ahead of it.
    let ahead: WorkAhead?
    /// The runs whose ending the owner chose to leave as it is.
    let leftAlone: Set<RunId>
    /// Whether the oldest item held is the session's first.
    let holdsStart: Bool
    /// The call the session's model is writing in, as last told.
    var writing: WritingCall? = nil
    /// The call the session's model thinks in, as last told.
    var thinking: WritingCall? = nil
    /// Whether the chat waits for its model to download. Then nothing works,
    /// and no line says that something does.
    var waitsForModel = false
    /// The names of the other chats its steps read, by their ids.
    var chats: [String: MarkedText] = [:]
}

/// The chat's rows, oldest first: its timeline, then its messages in the
/// inbox, then the sends on their way. Steps with nothing the owner reads
/// between them are one row, which holds what the model wrote before each,
/// unless those words stand in the talk above it. A try that was only sent back
/// on the way is in no row. What follows a run (the line
/// under it, the line that says it is at work) is placed after the run's last
/// item.
func chatRows(_ input: ChatRowsInput) -> [ChatRow] {
    var lastOfRun: [RunId: Int] = [:]
    for (index, item) in input.items.enumerated() {
        if let run = item.run { lastOfRun[run] = index }
    }
    let opensReview = opensWithReview(input)
    let stepOf = stepsById(input.items)
    let endings = endingsOnSteps(input.items, steps: stepOf)
    let thought = thoughtBefore(input.items, runs: input.runs)
    let inTheTalk = wordsInTheTalk(input.items, runs: input.runs)
    let ofRuns = RunItems(input.items)
    let onTheWay = sentBackOnTheWay(ofRuns.steps.values.flatMap(\.self)) {
        input.runs[$0]?.state == .ended
    }
    let kept = keptJobs(in: input.items)
    let needed = appsNeeded(input.items)
    let asked = askedByAnswer(input.items)
    var rows: [ChatRow] = []
    /// Where each run's rows begin: none of them stands above its first item.
    var firstRowOfRun: [RunId: Int] = [:]
    var steps: [StepItem] = []
    var said: Set<ItemId> = []
    /// Ends the steps gathered so far, as a row; `atWork` when the run is
    /// still at them.
    func endSteps(atWork: Bool = false) {
        if let row = workRow(
            steps, endings: endings, thought: thought, chats: input.chats,
            inTheTalk: inTheTalk, atWork: atWork)
        {
            rows.append(.work(row))
        }
        steps = []
    }
    /// Adds what the model wrote before the step, when it stands in the talk
    /// and is not there already.
    func say(before step: StepItem) {
        guard let words = step.said, inTheTalk.contains(step.id), said.insert(step.id).inserted
        else { return }
        endSteps()
        rows.append(.reply(ReplyRow(words, before: step)))
    }
    for (index, item) in input.items.enumerated() {
        if let run = item.run, firstRowOfRun[run] == nil { firstRowOfRun[run] = rows.count }
        // A question comes before its own step, and the words before both.
        if case .question(let question) = item, let step = stepOf[question.step] {
            say(before: step)
        }
        if case .step(let step) = item {
            say(before: step)
            if let last = steps.last, last.run != step.run { endSteps() }
            if !onTheWay.contains(step.id) { steps.append(step) }
        } else if !item.saysItsEnding(in: endings), !item.saysOutsideTextWasRead {
            endSteps()
            if case .reply(let reply) = item, reply.replyKind != .notice {
                add(reply, to: &rows, from: reply.run.flatMap { firstRowOfRun[$0] } ?? 0)
            } else if index == 0, opensReview {
                rows.append(.handedOn(item))
            } else {
                rows += itemRows(item, input: input, needed: needed, asked: asked)
            }
        }
        if let id = item.run, lastOfRun[id] == index, let run = input.runs[id] {
            endSteps(atWork: run.state != .ended)
            rows += artifactRows(of: ofRuns.steps[id] ?? [], in: id)
            afterRun(
                run, rows: &rows, from: firstRowOfRun[id] ?? 0, items: ofRuns, input: input)
            if run.state == .ended { rows += kept[id] ?? [] }
        }
    }
    endSteps()
    let drawn = Set(input.items.compactMap(\.idText))
    for message in input.waiting where !drawn.contains(message.id.rawValue) {
        rows.append(messageRow(message, input: input, needed: needed, asked: asked))
    }
    return rows + input.sends.map { .message($0) } + keepGoingRow(input)
}

extension StepItem {
    /// Whether the step made its artifact, rather than changed one.
    fileprivate var madeAnArtifact: Bool { label.hasPrefix("made_") }
}

/// The cards of what a run made or changed, one for each artifact. One that
/// the run only changed has a low card without a picture: a card shows its
/// artifact as it is now, so a second picture would show the same as the first.
private func artifactRows(of steps: [StepItem], in run: RunId) -> [ChatRow] {
    var carded: Set<ArtifactId> = []
    return steps.compactMap { step in
        guard let artifact = step.artifact, carded.insert(artifact).inserted else { return nil }
        // What a run makes and then changes was first made.
        return .artifact(
            step.madeAnArtifact
                ? ArtifactRow(id: artifact, madeAs: step.askedFor, changedBy: nil)
                : ArtifactRow(id: artifact, madeAs: nil, changedBy: .run(run)))
    }
}

/// Adds a run's reply under what is drawn of the run: only what the model
/// wrote after its steps, since the words before a step are drawn with it. A run
/// that wrote nothing after its steps, as one stopped while a tool ran, has
/// its last words for its reply. The run's rows all stand from `first` on,
/// so only those are looked through.
private func add(_ reply: ReplyItem, to rows: inout [ChatRow], from first: Int) {
    if let answer = reply.answer, answer.text.isEmpty {
        for index in rows.indices[first...].reversed() {
            guard case .reply(let words) = rows[index], words.beforeStep, words.run == reply.run
            else { continue }
            rows[index] = .reply(ReplyRow(reply, words: words.text))
            return
        }
        // The steps that hold the words are further back than what was read.
        rows.append(.reply(ReplyRow(reply, words: reply.text)))
        return
    }
    // A run that ended with only a question has no words of its own.
    guard !(reply.answer ?? reply.text).text.isEmpty else { return }
    rows.append(.reply(ReplyRow(reply, words: reply.answer ?? reply.text)))
}

/// The steps among the items, by their id.
private func stepsById(_ items: [Item]) -> [ItemId: StepItem] {
    var steps: [ItemId: StepItem] = [:]
    for case .step(let step) in items { steps[step.id] = step }
    return steps
}

/// How the ended questions whose steps the chat holds ended, by their step.
private func endingsOnSteps(_ items: [Item], steps: [ItemId: StepItem])
    -> [ItemId: QuestionEnding]
{
    var endings: [ItemId: QuestionEnding] = [:]
    for item in items {
        if case .question(let question) = item, let ending = question.ending,
            steps[question.step] != nil
        {
            // One answer was for every change of the question.
            for change in question.changes { endings[change.step] = ending }
        }
    }
    return endings
}

extension Item {
    /// Whether this is a question whose ending its step's line says.
    fileprivate func saysItsEnding(in endings: [ItemId: QuestionEnding]) -> Bool {
        guard case .question(let question) = self else { return false }
        return question.ending != nil && endings[question.step] != nil
    }
}

extension Item {
    /// Whether this is the line for the first outside text the chat read. The
    /// chat draws none: the note beside its name says it, and the first web
    /// search of every chat would part a run's steps with it.
    fileprivate var saysOutsideTextWasRead: Bool {
        guard case .marker(let marker) = self else { return false }
        return marker.marker == .readOutside
    }
}

/// Whether the first item held is a review's first message. The service
/// writes it so that a review starts with no words of the owner's, so
/// another area draws it as the review's start, not as the owner's message.
private func opensWithReview(_ input: ChatRowsInput) -> Bool {
    guard input.session.sessionKind == .review, input.holdsStart,
        case .message = input.items.first
    else { return false }
    return true
}

/// The rows an item gives by itself. A reply here is the service's notice: the
/// model's is added by `add`, which looks at the rows above it.
private func itemRows(
    _ item: Item, input: ChatRowsInput, needed: [ItemId: AppNeeded], asked: AskedByAnswer
) -> [ChatRow] {
    switch item {
    case .message(let message):
        // One the owner took back is gone from the chat. The record keeps it.
        return message.takenBack
            ? [] : [messageRow(message, input: input, needed: needed, asked: asked)]
    case .reply(let reply):
        return [
            .notice(
                NoticeRow(id: reply.id.rawValue, text: reply.text, ending: nil, outId: reply.outId))
        ]
    case .question(let question):
        // An open one stands over the message box.
        guard let ending = question.ending else { return [] }
        return [
            .asked(
                AskedRow(
                    id: ItemId(rawValue: question.id.rawValue), title: question.heading,
                    how: endingWords(ending)))
        ]
    case .undo(let undo):
        guard undo.finished else { return [.undone(undo.id, ChatWords.undoing)] }
        return [.undone(undo.id, ChatWords.undid(undo.undone.count, of: undo.planned))]
    case .marker(let marker):
        return [.divider(marker.id, marker.line)]
    case .copySaved, .fact:
        return [.handedOn(item)]
    case .choice(let choice):
        // One that was answered stands over its answer.
        let isSaid = choice.ending != nil && !asked.isOverItsAnswer(choice.id)
        return isSaid ? [.reply(ReplyRow(asked: choice))] : []
    case .handed(let handed):
        return [.handed(handed)]
    case .use(let use):
        return [.use(use)]
    case .step, .unknown:
        return []
    }
}

/// The apps the chat asked for, by the item that asked.
private func appsNeeded(_ items: [Item]) -> [ItemId: AppNeeded] {
    var needed: [ItemId: AppNeeded] = [:]
    for case .choice(let choice) in items { needed[choice.id] = choice.app }
    return needed
}

/// What Lamplighter asked, for the messages that answer it by a press.
private struct AskedByAnswer {
    /// The questions, by their id.
    var questions: [ItemId: MarkedText] = [:]
    /// The ones a message answers.
    var answered: Set<ItemId> = []

    func isOverItsAnswer(_ choice: ItemId) -> Bool { answered.contains(choice) }
}

private func askedByAnswer(_ items: [Item]) -> AskedByAnswer {
    var asked = AskedByAnswer()
    for item in items {
        switch item {
        case .choice(let choice) where choice.app == nil:
            asked.questions[choice.id] = asChatText(choice.question)
        case .message(let message) where !message.takenBack:
            if let choice = message.answers, asked.questions[choice] != nil {
                asked.answered.insert(choice)
            }
        default: break
        }
    }
    return asked
}

/// The run that is open in the chat, which reads what the owner sends now.
private func openRun(of session: Session) -> RunId? {
    session.state == .working || session.state == .asking ? session.run : nil
}

/// The row of a message. The one the service sends once an app is connected is
/// in its own words, so it is a line and never the owner's.
private func messageRow(
    _ message: MessageItem, input: ChatRowsInput, needed: [ItemId: AppNeeded],
    asked: AskedByAnswer
) -> ChatRow {
    guard message.text.source == .harness else {
        var row = MessageRow(
            saved: message, ahead: input.ahead, openRun: openRun(of: input.session))
        // One still in the inbox may be taken back, and the question stands in the
        // talk until it is read.
        row.asked = message.answers.flatMap {
            asked.isOverItsAnswer($0) ? asked.questions[$0] : nil
        }
        return .message(row)
    }
    guard let app = message.answers.flatMap({ needed[$0] }) else {
        // The ask is further back than what was read.
        return .divider(message.id, message.text)
    }
    return .connected(message.id, ConnectHereWords.connected(app))
}

private func endingWords(_ ending: QuestionEnding) -> AppWords {
    switch QuestionWords.ending.shown(ending) {
    case .words(let words): words
    case .notKnown: "It ended."
    }
}

extension Item {
    /// The run an item belongs to, when it belongs to one.
    public var run: RunId? {
        switch self {
        case .message(let item): item.run
        case .step(let item): item.run
        case .question(let item): item.run
        case .reply(let item): item.run
        case .copySaved(let item): item.run
        case .fact(let item): item.run
        case .marker(let item): item.run
        case .choice(let item): item.run
        case .handed(let item): item.run
        case .use(let item): item.run
        case .undo, .unknown: nil
        }
    }
}
