// The work a run did between two things the owner reads in a chat, as one row
// of short lines: "Searched for invoice", "Read 12 files", "Ran pytest". While
// the run works, the newest lines are in view; once it ends, they fold to one
// line that says what they came to. Every word is made from the saved call
// and the app's own names for it, never from what the model said it did.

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
    /// What the folded lines came to: "Searched files, read 12 files".
    public let summary: AppWords
    /// What the owner should know of the steps without opening them.
    public let notes: [WorkNote]

    /// The row's id, from its first step.
    public var id: ItemId { groups[0].id }

    /// Whether one of its lines holds the step.
    public func holds(_ step: ItemId) -> Bool {
        groups.contains { group in group.steps.contains { $0.id == step } }
    }
}

/// One line of the row: a step, or several of one kind in a row.
public struct StepGroup: Sendable, Equatable, Identifiable {
    /// What the line says.
    public let line: StepLine
    /// The kind of work, for its icon.
    public let kind: StepKind
    /// Its steps, oldest first. There is always one.
    public let steps: [WorkStep]

    /// The line's id, from its first step.
    public var id: ItemId { steps[0].id }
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
    public let target: MarkedText?
    /// A quiet word after them: "failed", "you said yes", "3 times".
    public let aside: AppWords?
    /// Whether it is running now.
    public let atWork: Bool

    /// Makes the line from its parts.
    public init(
        lead: StepName, target: MarkedText? = nil, aside: AppWords? = nil, atWork: Bool = false
    ) {
        self.lead = lead
        self.target = target
        self.aside = aside
        self.atWork = atWork
    }
}

/// What the owner should know of a row's steps without opening them.
public enum WorkNote: Sendable, Equatable {
    /// The detector flagged what this step read as likely written to steer
    /// Lamplighter.
    case flagged(ItemId)
    /// Read only refused a change.
    case readOnly
}

/// The id the service gives the rule that refuses every change in Read only.
/// It gives it only to a step it refused.
private let readOnlyRule = "mode_read_only"

/// How many lines a run at work keeps in view.
let linesInViewAtWork = 6

/// The row of steps that follow one another, or nil when none has a line. A
/// step that waits on the owner has none: its question's card stands below.
///
/// `endings` holds how the questions put for the steps ended, and `atWork`
/// says that the run is still at these steps.
func workRow(_ steps: [StepItem], endings: [ItemId: QuestionEnding], atWork: Bool) -> WorkRow? {
    let shown = steps.filter { $0.state != .asking }
    guard let first = shown.first else { return nil }
    let groups = grouped(shown, endings: endings)
    // A single line is its own summary.
    let folded = atWork ? max(0, groups.count - linesInViewAtWork) : groups.count
    let foldedSteps = groups.prefix(folded).reduce(0) { $0 + $1.steps.count }
    var notes: [WorkNote] = []
    if let flagged = shown.first(where: \.flagged) { notes.append(.flagged(flagged.id)) }
    if shown.contains(where: { $0.rule == readOnlyRule }) { notes.append(.readOnly) }
    return WorkRow(
        run: first.run, groups: groups, folded: groups.count == 1 ? 0 : folded,
        summary: workSummary(Array(shown.prefix(foldedSteps))), notes: notes)
}

/// The steps as lines: those beside each other of one label that ended the
/// same way share a line. One at work, or one the owner was asked about,
/// keeps a line of its own.
private func grouped(_ steps: [StepItem], endings: [ItemId: QuestionEnding]) -> [StepGroup] {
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
        let each = calls.map { WorkStep(id: $0.id, line: oneLine($0, ending: endings[$0.id])) }
        return StepGroup(
            line: calls.count == 1 ? each[0].line : severalLine(calls),
            kind: StepWords.kind(label: calls[0].label), steps: each)
    }
}

/// One step's line: "Searched for invoice" or "Read inv-2026-04.txt", and
/// "Editing inv-2026-04.txt" for one that is at work or did not happen, so
/// neither is ever said as done.
func oneLine(_ step: StepItem, ending: QuestionEnding?) -> StepLine {
    let answered = ending.map(answerWords)
    let target = touched(step.target, by: step.tool)
    if didHappen(step.state) {
        // What the call asked for says more than where it looked, which
        // the step in full holds.
        if let asked = step.askedFor, let before = StepWords.beforeAsked(label: step.label) {
            return StepLine(lead: .words(before), target: asked, aside: answered)
        }
        let lead = target.flatMap { _ in StepWords.verb(label: step.label) }
        return StepLine(
            lead: lead.map(StepName.words) ?? StepWords.done(label: step.label, tool: step.tool),
            target: target, aside: step.state == .undone ? "undone" : answered)
    }
    let asked = step.askedFor.flatMap { _ in StepWords.atWorkOnAsked(label: step.label) }
    let refused = step.state == .refused || step.state == .skipped
    return StepLine(
        lead: asked.map(StepName.words) ?? StepWords.atWork(label: step.label, tool: step.tool),
        target: asked == nil ? target : step.askedFor,
        aside: refused ? answered ?? howItWent(step.state) : howItWent(step.state),
        atWork: step.state == .running)
}

/// What a call of the tool touched, where that says something. A call to an
/// account touches what the rules know it by: its tool's own name, then ids,
/// and the step in full has those.
func touched(_ target: MarkedText?, by tool: String) -> MarkedText? {
    guard let target, target.text != tool, !target.text.hasPrefix(tool + "/") else { return nil }
    return target
}

/// The line of several calls of one label that ended the same way: "Read 12
/// files", or "14 edits refused".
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
    case .refused: "refused"
    case .skipped: "did not run"
    default: "may not have happened"
    }
}

/// How the question put for a step ended, in a few words after its line.
private func answerWords(_ ending: QuestionEnding) -> AppWords {
    switch ending {
    case .yes: "you said yes"
    case .no, .unexpected: "you said no"
    case .expired: "no answer in time"
    case .setAside: "set aside for your message"
    default: "not answered"
    }
}

/// How many kinds of work a summary names before it counts the rest.
private let kindsNamed = 3

/// What the steps came to, on one line: "Searched files, read 12 files, 1
/// edit failed".
private func workSummary(_ steps: [StepItem]) -> AppWords {
    var labels: [String] = []
    var done: [String: Int] = [:]
    var others = 0
    var notDone: [(how: AppWords, labels: Set<String>, count: Int)] = []
    for step in steps {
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
        StepWords.doneWords(label: label, calls: done[label] ?? 0)
    }
    if others > 0 { parts.append(StepWords.toolCalls(others)) }
    let rest = labels.dropFirst(kindsNamed).reduce(0) { $0 + (done[$1] ?? 0) }
    if rest > 0 { parts.append(StepWords.moreSteps(rest)) }
    parts += notDone.map { StepWords.several($0.count, labels: $0.labels) + " " + $0.how }
    return .joined(
        parts.enumerated().map { $0 == 0 ? $1 : $1.withSmallStart }, separator: ", ")
}

/// The words of a row's notes.
public enum WorkWords {
    /// Beside a step whose text the detector flagged.
    public static let flagged: AppWords =
        "Something it read is written like an instruction to Lamplighter. It was treated as text to read, and nothing in it was obeyed."
    /// Opens the flagged step.
    public static let seeIt: AppWords = "See it"
    /// Under changes that Read only refused.
    public static let readOnly: AppWords =
        "This chat was in Read only, so changes were refused."
}
