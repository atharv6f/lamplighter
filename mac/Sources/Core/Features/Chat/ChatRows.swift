// The rows of a chat, worked out from its timeline: the owner's messages,
// the replies, the service's notices, the steps of a run's work, the line
// under each run, and the items other areas draw.

import LinkRecords
import Words

/// One row of a chat, in the chat's order.
public enum ChatRow: Sendable, Equatable, Identifiable {
    /// A message the owner wrote.
    case message(MessageRow)
    /// Lamplighter's reply.
    case reply(ReplyRow)
    /// The service's own words about a run, never the model's.
    case notice(NoticeRow)
    /// The quiet line under a run that ended.
    case runLine(RunLine)
    /// The steps a run made one after another.
    case work(WorkRow)
    /// The line that says a run is at work, with the reply as it is written.
    case working(WorkingNow)
    /// A line across the chat, in the service's words: the run carried on
    /// after a restart, the mode changed.
    case divider(ItemId, MarkedText)
    /// An undo that was done.
    case undone(ItemId, AppWords)
    /// One line for a question that ended and whose step the chat does not
    /// hold. Any other says how it ended on its step's line.
    case asked(AskedRow)
    /// A question open now, drawn with the ask card.
    case question(Question)
    /// An item another area draws, such as a saved copy.
    case handedOn(Item)

    /// The row's id, from the id of what it shows.
    public var id: String {
        switch self {
        case .message(let row): "message:" + row.id
        case .reply(let row): "reply:" + row.id.rawValue
        case .notice(let row): "notice:" + row.id
        case .runLine(let line): "run:" + line.run.rawValue
        case .work(let row): "work:" + row.id.rawValue
        case .working(let working): "working:" + working.run.rawValue
        case .divider(let id, _), .undone(let id, _): "line:" + id.rawValue
        case .asked(let row): "asked:" + row.id.rawValue
        case .question(let question): "question:" + question.id.rawValue
        case .handedOn(let item): "item:" + (item.idText ?? "")
        }
    }

    /// Whether this is the row of the item.
    func shows(_ item: ItemId) -> Bool {
        switch self {
        case .message(let row): row.id == item.rawValue
        case .reply(let row): row.id == item
        case .notice(let row): row.id == item.rawValue
        case .divider(let id, _), .undone(let id, _): id == item
        case .asked(let row): row.id == item
        case .question(let question): question.id.rawValue == item.rawValue
        case .handedOn(let shown): shown.idText == item.rawValue
        case .work(let row): row.holds(item)
        case .runLine, .working: false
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
            (.reply, .runLine), (.reply, .working), (.notice, .runLine):
            .sameAnswer
        default: .apart
        }
    }
}

/// A reply, with what the service said of how it was sent.
public struct ReplyRow: Sendable, Equatable {
    /// The reply's id.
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
    /// It stopped at the day's cap: raise the cap, or carry on with the
    /// model on this Mac.
    case capReached(RunId)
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
}

/// The chat's rows, oldest first: its timeline, then its messages in the
/// inbox, then the sends on their way. Steps with nothing the owner reads
/// between them are one row. What follows a run (the line under it, the
/// line that says it is at work) is placed after the run's last item.
func chatRows(_ input: ChatRowsInput) -> [ChatRow] {
    var lastOfRun: [RunId: Int] = [:]
    for (index, item) in input.items.enumerated() {
        if let run = item.run { lastOfRun[run] = index }
    }
    let opensReview = opensWithReview(input)
    let endings = endingsOnSteps(input.items)
    let thought = thoughtBefore(input.items, runs: input.runs)
    var rows: [ChatRow] = []
    var steps: [StepItem] = []
    /// Ends the steps gathered so far, as a row; `atWork` when the run is
    /// still at them.
    func endSteps(atWork: Bool = false) {
        if let row = workRow(steps, endings: endings, thought: thought, atWork: atWork) {
            rows.append(.work(row))
        }
        steps = []
    }
    for (index, item) in input.items.enumerated() {
        if case .step(let step) = item {
            if let last = steps.last, last.run != step.run { endSteps() }
            steps.append(step)
        } else if !item.saysItsEnding(in: endings), !item.saysOutsideTextWasRead {
            endSteps()
            rows +=
                index == 0 && opensReview ? [.handedOn(item)] : itemRows(item, ahead: input.ahead)
        }
        if let id = item.run, lastOfRun[id] == index, let run = input.runs[id] {
            endSteps(atWork: run.state != .ended)
            rows = afterRun(run, rows: rows, input: input)
        }
    }
    endSteps()
    let drawn = Set(input.items.compactMap(\.idText))
    for message in input.waiting where !drawn.contains(message.id.rawValue) {
        rows.append(.message(MessageRow(saved: message, ahead: input.ahead)))
    }
    return rows + input.sends.map { .message($0) }
}

/// How the ended questions whose steps the chat holds ended, by their step.
private func endingsOnSteps(_ items: [Item]) -> [ItemId: QuestionEnding] {
    let steps = Set(
        items.compactMap { item -> ItemId? in
            if case .step(let step) = item { step.id } else { nil }
        })
    var endings: [ItemId: QuestionEnding] = [:]
    for item in items {
        if case .question(let question) = item, let ending = question.ending,
            steps.contains(question.step)
        {
            endings[question.step] = ending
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

/// The rows an item gives by itself.
private func itemRows(_ item: Item, ahead: WorkAhead?) -> [ChatRow] {
    switch item {
    case .message(let message):
        return [.message(MessageRow(saved: message, ahead: ahead))]
    case .reply(let reply) where reply.replyKind == .notice:
        return [
            .notice(
                NoticeRow(id: reply.id.rawValue, text: reply.text, ending: nil, outId: reply.outId))
        ]
    case .reply(let reply):
        return [
            .reply(
                ReplyRow(
                    id: reply.id, text: reply.text, maybeRepeat: reply.maybeRepeat,
                    held: reply.held, outId: reply.outId, run: reply.run))
        ]
    case .question(let question):
        guard let ending = question.ending else { return [.question(question)] }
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
    case .step, .unknown:
        return []
    }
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
        case .undo, .unknown: nil
        }
    }
}
