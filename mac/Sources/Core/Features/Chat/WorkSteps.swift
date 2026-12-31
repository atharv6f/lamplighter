// The work a run did between two things the owner reads in a chat, as one row
// of short lines: "Searched for invoice", "Read 12 files", "Ran pytest". While
// the run works, the newest lines are in view; once it ends, they fold to how
// many were completed and what they came to. Every word is made from the saved call
// and the app's own names for it, never from what the model said it did.

import Foundation
import LinkRecords
import Words

/// The steps of a run that follow one another in a chat, as one row.
public struct WorkRow: Sendable, Equatable {
    /// The run.
    public let run: RunId
    /// Its lines, oldest first. There is always one.
    public let groups: [StepGroup]
    /// How many of the first lines are folded until the owner opens the row.
    public let folded: Int
    /// What the folded lines came to.
    public let summary: WorkSummary
    /// What the owner should know of the steps without opening them.
    public let notes: [WorkNote]

    /// The row's id, from its first step.
    public var id: ItemId { groups[0].id }

    /// Whether one of its lines holds the step.
    public func holds(_ step: ItemId) -> Bool {
        groups.contains { group in group.steps.contains { $0.id == step } }
    }
}

/// What a row's folded lines came to: how many were completed, then what they
/// did.
public struct WorkSummary: Sendable, Equatable {
    /// "Completed 4 steps", or "Completed 3 of 4 steps".
    public let completed: AppWords
    /// Whether every one of them was.
    public let all: Bool
    /// "Searched files", "Read 12 files", each with its own icon.
    public let parts: [WorkPart]
}

/// One thing the steps came to, by what its icon says.
public struct WorkPart: Sendable, Equatable {
    /// What the icon says of the words.
    public let mark: WorkMark
    /// "Read 12 files", "1 edit failed".
    public let words: AppWords
}

/// What the icon beside a part says.
public enum WorkMark: Sendable, Equatable {
    /// The kind of work that was done.
    case did(StepKind)
    /// Work that did not plainly happen.
    case notDone
    /// More kinds of work than are named.
    case more
}

/// One line of the row: a step, or several of one kind in a row.
public struct StepGroup: Sendable, Equatable, Identifiable {
    /// What the line says.
    public let line: StepLine
    /// The kind of work, for its icon.
    public let kind: StepKind
    /// Whether its steps plainly happened. They all went the same way.
    let happened: Bool
    /// Its steps, oldest first. There is always one.
    public let steps: [WorkStep]
    /// What the model thought before the first of them, on a line above.
    public let thought: Thought?

    /// The line's id, from its first step.
    public var id: ItemId { steps[0].id }
}

/// The model thinking before a step.
public struct Thought: Sendable, Equatable {
    /// "Thought for 4 s".
    public let words: AppWords
    /// The step it led to, whose record holds what the model wrote.
    public let step: ItemId
}

/// One step, as a line of its own.
public struct WorkStep: Sendable, Equatable, Identifiable {
    /// The step.
    public let id: ItemId
    /// What the line says.
    public let line: StepLine
}

/// The words of one line: what was done, to what, and how it went when that
/// needs saying.
public struct StepLine: Sendable, Equatable {
    /// "Read", "Read 12 files", or a tool's name.
    public let lead: StepName
    /// What it touched or asked for, as the service saved it.
    public var target: MarkedText? = nil
    /// A quiet word after them: "failed", "you allowed it", "3 times".
    public var aside: AppWords? = nil
    /// Whether it is running now.
    public var atWork = false
}

/// What the owner should know of a row's steps without opening them.
public enum WorkNote: Sendable, Equatable {
    /// The detector flagged what this step read as likely written to steer
    /// Lamplighter.
    case flagged(ItemId)
    /// Read only refused a change.
    case readOnly
    /// A search passed over things kept on this Mac.
    case leftOut(LeftOut)
}

/// The id the service gives the rule that refuses every change in Read only.
/// It gives it only to a step it refused.
private let readOnlyRule = "mode_read_only"

/// A shorter thought than this is not worth a line.
private let leastThought = 1.0

/// How long the model thought before each step that began a model call: the
/// time since the step before it ended, or since the run's work began. Nothing is
/// said of a call whose start is not held here, of one that wrote to the
/// owner before its step, or of the first one after a mark in the run, such
/// as a restart, whose time was not all thinking.
func thoughtBefore(_ items: [Item], runs: [RunId: Run]) -> [ItemId: Double] {
    var thought: [ItemId: Double] = [:]
    /// The model call each run is at, and the time it has reached.
    var reached: [RunId: (call: Int, at: Date)] = [:]
    /// The runs whose newest call wrote to the owner before its first step.
    var wrote: Set<RunId> = []
    for item in items {
        if case .reply(let reply) = item, let run = reply.run { wrote.insert(run) }
        // Outside text read for the first time stopped nothing.
        if case .marker(let marker) = item, marker.marker != .readOutside, let run = marker.run {
            reached[run] = nil
        }
        guard case .step(let step) = item else { continue }
        let wroteFirst = wrote.remove(step.run) != nil || step.said != nil
        var before = reached[step.run]
        if before == nil, step.step == 1 { before = runs[step.run].map { (0, $0.workSince.date) } }
        if let before, before.call != step.step {
            let seconds = step.at.date.timeIntervalSince(before.at)
            if seconds >= leastThought, !wroteFirst { thought[step.id] = seconds }
        }
        let ended = (step.endedAt ?? step.at).date
        reached[step.run] = (step.step, max(ended, before?.at ?? ended))
    }
    return thought
}

/// How many lines a run at work keeps in view.
let linesInViewAtWork = 6

/// The row of steps that follow one another, or nil when none has a line. A
/// step that waits on the owner has none: its question's card stands below.
///
/// `endings` holds how the questions put for the steps ended, `thought` the
/// seconds the model thought before a step, `chats` the names of the chats a
/// step may have read, and `atWork` says that the run is still at these steps.
func workRow(
    _ steps: [StepItem], endings: [ItemId: QuestionEnding], thought: [ItemId: Double],
    chats: [String: MarkedText] = [:], atWork: Bool
) -> WorkRow? {
    let shown = steps.filter { $0.state != .asking }
    guard let first = shown.first else { return nil }
    let groups = grouped(shown, endings: endings, thought: thought, chats: chats)
    // A single line is its own summary. What is still running stays in view.
    let over = atWork ? groups.prefix { !$0.line.atWork }.count : groups.count
    let folded = atWork ? min(over, max(0, groups.count - linesInViewAtWork)) : over
    let foldedSteps = groups.prefix(folded).reduce(0) { $0 + $1.steps.count }
    var notes: [WorkNote] = []
    if let flagged = shown.first(where: \.flagged) { notes.append(.flagged(flagged.id)) }
    if shown.contains(where: { $0.rule == readOnlyRule }) { notes.append(.readOnly) }
    if let left = LeftOut(shown) { notes.append(.leftOut(left)) }
    return WorkRow(
        run: first.run, groups: groups, folded: groups.count == 1 ? 0 : folded,
        summary: workSummary(
            Array(shown.prefix(foldedSteps)), lines: Array(groups.prefix(folded))),
        notes: notes)
}

/// The steps as lines: those beside each other of one label that ended the
/// same way share a line. One at work, or one the owner was asked about,
/// keeps a line of its own. What the model thought between steps that share a
/// line is left out: it would part them again.
private func grouped(
    _ steps: [StepItem], endings: [ItemId: QuestionEnding], thought: [ItemId: Double],
    chats: [String: MarkedText]
) -> [StepGroup] {
    func share(_ one: StepItem, _ other: StepItem) -> Bool {
        one.label == other.label && one.tool == other.tool && one.state == other.state
            && one.state != .running && endings[one.id] == nil && endings[other.id] == nil
    }
    var runs: [[StepItem]] = []
    for step in steps {
        if let last = runs.last?.last, share(last, step) {
            runs[runs.count - 1].append(step)
        } else {
            runs.append([step])
        }
    }
    return runs.map { calls in
        let each = calls.map {
            WorkStep(id: $0.id, line: oneLine($0, ending: endings[$0.id], chats: chats))
        }
        return StepGroup(
            line: calls.count == 1 ? each[0].line : severalLine(calls),
            kind: StepWords.kind(label: calls[0].label), happened: didHappen(calls[0].state),
            steps: each,
            thought: thought[calls[0].id].map {
                Thought(words: WorkWords.thought(seconds: $0), step: calls[0].id)
            })
    }
}

/// The steps that run a program, which fails by what it says at its end.
private let ranLabels: Set<String> = ["ran_command", "ran_tests"]

/// One step's line: "Searched for invoice" or "Read inv-2026-04.txt", and
/// "Editing inv-2026-04.txt" for one that is at work or did not happen, so
/// neither is ever said as done. A command that failed did run: "Ran pytest",
/// then "failed". `chats` are the names of the chats it may have read.
func oneLine(
    _ step: StepItem, ending: QuestionEnding?, chats: [String: MarkedText] = [:]
) -> StepLine {
    // A yes given hours later runs nothing by itself: the line says so, and
    // the call made again after it has a line of its own.
    let unused = ending == .yes && step.state == .skipped
    let answered = unused ? nil : ending.map(answerWords)
    let target = touched(step.target, by: step.tool)
    let askedFor = asked(by: step, chats: chats)
    let ranAndFailed = step.state == .failed && ranLabels.contains(step.label)
    if didHappen(step.state) || ranAndFailed {
        let aside = ranAndFailed ? howItWent(step.state) : answered
        // What the call asked for says more than where it looked, which
        // the step in full holds.
        if let asked = askedFor, let before = StepWords.beforeAsked(label: step.label) {
            return StepLine(lead: .words(before), target: asked, aside: aside)
        }
        let lead = target.flatMap { _ in StepWords.verb(label: step.label) }
        return StepLine(
            lead: lead.map(StepName.words) ?? StepWords.done(label: step.label, tool: step.tool),
            target: target, aside: step.state == .undone ? "undone" : aside)
    }
    let asked = askedFor.flatMap { _ in StepWords.atWorkOnAsked(label: step.label) }
    let refused = step.state == .refused || step.state == .skipped
    return StepLine(
        lead: asked.map(StepName.words) ?? StepWords.atWork(label: step.label, tool: step.tool),
        target: asked == nil ? target : askedFor,
        aside: refused ? answered ?? howItWent(step.state) : howItWent(step.state),
        atWork: step.state == .running)
}

/// What the call asked for. One that reads another chat asks for it by its id,
/// which its name stands in for, and one with no name to show says nothing.
private func asked(by step: StepItem, chats: [String: MarkedText]) -> MarkedText? {
    guard step.label == readChatLabel else { return step.askedFor }
    return step.askedFor.flatMap { chats[$0.text] }
}

private let artifactTools: Set = [
    "make_artifact", "read_artifact", "change_artifact", "find_artifacts", "fill_sheet",
]

private let readChatLabel = "read_chat"

/// The names of the chats these items say the model read, by their ids.
@MainActor func chatsRead(in items: [Item], of session: Session, store: Store)
    -> [String: MarkedText]
{
    var names: [String: MarkedText] = [:]
    for case .step(let step) in items where step.label == readChatLabel {
        guard let id = step.askedFor?.text, let chat = store.sessions[SessionId(rawValue: id)]
        else { continue }
        if let name = chat.name {
            names[id] = markedText(ofPlain: name, source: .you)
        } else if case .firstWords(let words) = chatName(chat) {
            names[id] = words
        }
    }
    return names
}

/// What a call of the tool touched, where that says something. A call to an
/// account touches what the rules know it by: its tool's own name, then ids,
/// and the step in full has those. One that reads the rest of a long output
/// touches it by the code it was saved under, and one that reads another chat
/// by that chat's id. The tools for artifacts all touch one word.
func touched(_ target: MarkedText?, by tool: String) -> MarkedText? {
    guard tool != "read_output", tool != "read_chat",
        !artifactTools.contains(tool)
    else { return nil }
    guard let target, target.text != tool, !target.text.hasPrefix(tool + "/") else { return nil }
    return target
}

/// The line of several calls of one label that ended the same way: "Read 12
/// files", or "14 edits blocked".
private func severalLine(_ calls: [StepItem]) -> StepLine {
    let first = calls[0]
    if let how = howItWent(first.state) {
        return StepLine(
            lead: .words(StepWords.several(calls.count, labels: [first.label]) + " " + how))
    }
    let undone: AppWords? = first.state == .undone ? "undone" : nil
    let lead = StepWords.done(label: first.label, tool: first.tool, calls: calls.count)
    // A tool named by its own name has no count in it.
    let known = StepWords.verb(label: first.label) != nil
    return StepLine(lead: lead, aside: undone ?? (known ? nil : "\(countWords(calls.count)) times"))
}

/// Whether a step in this state plainly happened.
func didHappen(_ state: StepState) -> Bool {
    state == .done || state == .undone
}

/// How a step that is over and did not plainly happen went, or nil for any
/// other. A state this app does not know is not claimed as done either.
private func howItWent(_ state: StepState) -> AppWords? {
    switch state {
    case .done, .undone, .running, .asking: nil
    case .failed: "failed"
    case .refused: "blocked"
    case .skipped: "didn't run"
    default: "may not have happened"
    }
}

/// How the question put for a step ended, in a few words after its line.
private func answerWords(_ ending: QuestionEnding) -> AppWords {
    switch ending {
    case .yes: "you allowed it"
    case .no, .unexpected: "you didn't allow it"
    case .expired: "timed out"
    case .setAside: "set aside for your message"
    default: "not answered"
    }
}

/// How many kinds of work a summary names before it counts the rest.
private let kindsNamed = 3

/// What the steps came to. The count is of the lines that open under it, so
/// the owner finds as many as it says.
private func workSummary(_ steps: [StepItem], lines: [StepGroup]) -> WorkSummary {
    let completed = lines.filter(\.happened).count
    return WorkSummary(
        completed: WorkWords.completed(completed, of: lines.count),
        all: completed == lines.count, parts: workParts(steps))
}

/// "Searched files", "Read 12 files", "1 edit failed". A step at work has no
/// part: it is not done, and has not failed.
private func workParts(_ steps: [StepItem]) -> [WorkPart] {
    var labels: [String] = []
    var done: [String: Int] = [:]
    var others = 0
    var notDone: [(how: AppWords, labels: Set<String>, count: Int)] = []
    for step in steps where step.state != .running {
        if let how = howItWent(step.state) {
            if let at = notDone.firstIndex(where: { $0.how == how }) {
                notDone[at].labels.insert(step.label)
                notDone[at].count += 1
            } else {
                notDone.append((how, [step.label], 1))
            }
        } else if StepWords.verb(label: step.label) == nil {
            others += 1
        } else {
            if done[step.label] == nil { labels.append(step.label) }
            done[step.label, default: 0] += 1
        }
    }
    var parts = labels.prefix(kindsNamed).compactMap { label in
        StepWords.doneWords(label: label, calls: done[label] ?? 0).map {
            WorkPart(mark: .did(StepWords.kind(label: label)), words: $0)
        }
    }
    if others > 0 {
        parts.append(WorkPart(mark: .did(.other), words: StepWords.toolCalls(others)))
    }
    let rest = labels.dropFirst(kindsNamed).reduce(0) { $0 + (done[$1] ?? 0) }
    if rest > 0 { parts.append(WorkPart(mark: .more, words: StepWords.moreSteps(rest))) }
    return parts
        + notDone.map {
            WorkPart(
                mark: .notDone,
                words: StepWords.several($0.count, labels: $0.labels) + " " + $0.how)
        }
}

/// The words of a row's notes.
public enum WorkWords {
    /// The model thinking before a step.
    static func thought(seconds: Double) -> AppWords {
        "Thought for " + ChatWords.shortTime(seconds: seconds)
    }
    /// In place of a thought the model sent no words for.
    public static let noThought: AppWords = "The model didn't show its thinking"
    /// Over a run's folded steps: how many of them happened.
    static func completed(_ count: Int, of all: Int) -> AppWords {
        let steps: AppWords = all == 1 ? "step" : "steps"
        guard count < all else { return "Completed \(countWords(all)) " + steps }
        return "Completed \(countWords(count)) of \(countWords(all)) " + steps
    }

    /// Beside a step whose text the detector flagged.
    public static let flagged: AppWords =
        "Some text it read looks like instructions to Lamplighter. Check the reply before you rely on it."
    /// Opens the flagged step.
    public static let seeIt: AppWords = "See it"
    /// Beside `readOnly`: it opens the list of the chat's modes.
    public static let changeMode: AppWords = "Change mode"
    /// Under steps the mode blocked.
    public static let readOnly: AppWords = "Changes were blocked because this chat is Read only"
}
