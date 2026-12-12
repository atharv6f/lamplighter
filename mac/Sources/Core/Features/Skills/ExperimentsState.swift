// The book of experiments: every run on the practice tasks and every
// decision of the gate, newest first, a page at a time. The list only
// grows; it is the evidence a change is kept on. An experiment opens in
// place on the tasks that changed.

import Foundation
import LinkRecords
import Words

/// What the page of experiments draws.
public struct ExperimentsState: Sendable, Equatable {
    /// The experiments, or why they are not shown yet.
    public let book: SkillsRead<[ExperimentsRow]>
    /// Whether there are more to read as the owner scrolls.
    public let more: MorePages
}

/// One experiment.
public struct ExperimentsRow: Sendable, Equatable {
    /// Its id, which opens it.
    public let id: String
    /// When it was planned: "5 Dec".
    public let when: AppWords
    /// What it compares, as the service wrote it.
    public let what: MarkedText
    /// What it found and cost.
    public let detail: AppWords
    /// The gate's outcome, once decided.
    public let outcome: ShownValue?
    /// Whether the gate kept the change.
    public let verdict: SkillsVerdict
}

/// The page from the pages of its list read.
public func experimentsState(_ read: ReadState<PagedList<ExperimentListReturns>>, zone: DrawingZone)
    -> ExperimentsState
{
    let more: MorePages =
        if case .loaded(let list) = read { list.more } else { .end }
    return ExperimentsState(
        book: skillsRead(read) { list in
            list.pages.flatMap(\.experiments).map { experimentsRow($0, zone: zone) }
        },
        more: more)
}

/// One experiment's row.
private func experimentsRow(_ experiment: Experiment, zone: DrawingZone) -> ExperimentsRow {
    var found: [AppWords] = []
    if experiment.set == "held_out" { found.append("On held-back tasks.") }
    if let up = experiment.up, let down = experiment.down, let same = experiment.same {
        found.append(skillsUpDownSame(up: up, down: down, same: same) + ".")
    }
    // A run with no price says nothing of its cost, rather than "no price".
    if let cost = experiment.cost { found.append("Cost " + moneyWords(cost) + ".") }
    let outcome = experiment.outcome.map {
        SkillsWords.shown($0, in: SkillsWords.experimentOutcome)
    }
    return ExperimentsRow(
        id: experiment.id, when: skillsShortDate(experiment.plannedAt.date, in: zone),
        what: experiment.what, detail: AppWords.joined(found, separator: " "),
        outcome: outcome,
        verdict: experiment.outcome == "keep"
            ? .passed : experiment.outcome == "reject" ? .failed : .unclear)
}

/// A task whose result an experiment changed: its name, and its result on
/// each side, as the bench wrote them.
public struct ExperimentsTask: Sendable, Equatable {
    /// The task's name.
    public let task: RecordText
    /// Its result on the first side.
    public let before: RecordText
    /// Its result on the second.
    public let after: RecordText
}

/// The tasks an opened experiment changed, from its read.
public func experimentTasks(_ read: ReadState<ExperimentGetReturns>)
    -> SkillsRead<[ExperimentsTask]>
{
    skillsRead(read) { answer in
        answer.changedTasks.map {
            ExperimentsTask(
                task: RecordText($0.task, look: .mono), before: RecordText($0.before, look: .mono),
                after: RecordText($0.after, look: .mono))
        }
    }
}
