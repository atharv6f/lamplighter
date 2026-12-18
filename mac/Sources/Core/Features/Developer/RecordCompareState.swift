// "What changed": two runs picked side by side, the first model call at which
// they differ and what differs between their configs; and, for a job, the
// first stored config under which its check began to fail. The runs to pick
// from are the ones the app holds: those the stream told it of and today's.

import Foundation
import LinkRecords
import Words

/// What the page draws.
public struct RecordCompareState: Sendable, Equatable {
    /// The runs that can be picked, newest first.
    public let choices: [RecordCompareChoice]
    /// The run picked first.
    public let first: RecordCompareChoice?
    /// The run it is compared against.
    public let second: RecordCompareChoice?
    /// Where they differ, once both are picked.
    public let difference: ReadState<RecordCompareDifference>
    /// The jobs whose check can be traced back, from the runs held.
    public let jobs: [RecordCompareJob]
    /// The job picked for the search.
    public let job: RecordCompareJob?
    /// The search's finding, once asked for.
    public let finding: ReadState<RecordCompareFinding>
}

/// A run that can be picked.
public struct RecordCompareChoice: Sendable, Equatable {
    /// The run.
    public let id: RunId
    /// Its name in the picker.
    public let name: DeveloperRunName
}

/// A job that can be picked.
public struct RecordCompareJob: Sendable, Equatable {
    /// The job.
    public let id: JobId
    /// Its name in the picker.
    public let name: RecordText
}

/// Where two runs differ.
public struct RecordCompareDifference: Sendable, Equatable {
    /// "The first step that differs is step 5", or that none does.
    public let firstStep: AppWords
    /// What differs there, in the harness's words.
    public let line: MarkedText?
    /// Whether their configs or their code differ, in words.
    public let versions: AppWords
    /// The parts of the config that differ.
    public let parts: [RecordCompareConfigPart]
}

/// One part of a config that differs between the two runs.
public struct RecordCompareConfigPart: Sendable, Equatable {
    /// What kind of part, as the code names it.
    public let surface: RecordText
    /// Which: a skill's name, a setting's key.
    public let target: RecordText
    /// Its text in the first run's config. Nil when it is new.
    public let before: MarkedText?
    /// Its text in the second's. Nil when it is gone.
    public let after: MarkedText?
    /// Whether the second allows something the first did not.
    public let loosens: Bool
}

/// When a job's check began to fail.
public struct RecordCompareFinding: Sendable, Equatable {
    /// The last config the check passed under, nil when none is stored.
    public let passedOn: RecordText?
    /// The first config it failed under, nil when it never failed.
    public let failedOn: RecordText?
}

/// What the page reads and what was picked on it.
public struct RecordComparePicks: Sendable, Equatable {
    /// The run picked first.
    public let first: RunId?
    /// The run it is compared against.
    public let second: RunId?
    /// The job picked for the search.
    public let job: JobId?

    /// The picks.
    public init(first: RunId?, second: RunId?, job: JobId?) {
        self.first = first
        self.second = second
        self.job = job
    }
}

/// The page, from the runs the app holds, the picks and the two reads.
@MainActor public func recordCompareState(
    picks: RecordComparePicks, today: ReadState<RecordDayReturns>,
    compared: ReadState<RecordCompareReturns>, found: ReadState<RecordFirstFailureReturns>,
    store: Store, now: Date, zone: DrawingZone
) -> RecordCompareState {
    let runs = heldRuns(store: store, today: today)
    let choices = runs.map { run in
        RecordCompareChoice(
            id: run.id,
            name: developerRunName(
                run, session: store.sessions[run.session], now: now, zone: zone))
    }
    let jobs = recordCompareJobs(runs)
    return RecordCompareState(
        choices: choices, first: choices.first { $0.id == picks.first },
        second: choices.first { $0.id == picks.second },
        difference: compared.developerMapped { recordCompareDifference($0.difference) },
        jobs: jobs, job: jobs.first { $0.id == picks.job },
        finding: found.developerMapped(recordCompareFinding))
}

/// The runs the store holds and today's, each once, newest first.
@MainActor private func heldRuns(store: Store, today: ReadState<RecordDayReturns>) -> [Run] {
    var byId = store.runs
    if case .loaded(let answer) = today {
        for run in answer.runs where byId[run.id] == nil {
            byId[run.id] = run
        }
    }
    return byId.values.sorted { ($0.startedAt, $0.id.rawValue) > ($1.startedAt, $1.id.rawValue) }
}

/// Each job the runs name, once, in the order of its newest run.
private func recordCompareJobs(_ runs: [Run]) -> [RecordCompareJob] {
    var seen: Set<JobId> = []
    return runs.compactMap { run in
        guard let job = run.job?.job, seen.insert(job).inserted else { return nil }
        return RecordCompareJob(id: job, name: RecordText(job.rawValue))
    }
}

func recordCompareDifference(_ difference: RunDifference) -> RecordCompareDifference {
    RecordCompareDifference(
        firstStep: difference.firstStep.map { "The first step that differs is step \($0)" }
            ?? "No step differs",
        line: difference.line, versions: versionsWords(difference),
        parts: difference.parts.map { part in
            RecordCompareConfigPart(
                surface: RecordText(part.surface.rawValue, look: .mono),
                target: RecordText(part.target), before: part.before, after: part.after,
                loosens: part.loosens)
        })
}

private func versionsWords(_ difference: RunDifference) -> AppWords {
    switch (difference.configDiffers, difference.codeDiffers) {
    case (true, true): "They ran with different configs and different code."
    case (true, false): "They ran with different configs and the same code."
    case (false, true): "They ran with the same config and different code."
    case (false, false): "They ran with the same config and the same code."
    }
}

private func recordCompareFinding(_ answer: RecordFirstFailureReturns) -> RecordCompareFinding {
    RecordCompareFinding(
        passedOn: answer.before.map { RecordText($0.rawValue, look: .mono) },
        failedOn: answer.config.map { RecordText($0.rawValue, look: .mono) })
}
