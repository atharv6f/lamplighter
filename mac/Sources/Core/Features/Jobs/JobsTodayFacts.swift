// How a job stands today, for its row in the list: a question it asks, a run
// at work, then how today's newest occurrence that ran went, from the run
// ledger. A failure the owner has not looked at yet still shows after the day
// it happened, since it is in what needs the owner.

import LinkRecords
import Words

/// What the list knows of today, gathered once for every row.
struct JobsTodayFacts {
    /// Today's occurrences, newest first, and the last run of each that ran.
    let occurrences: [Occurrence]
    let runs: [RunId: Run]
    let attention: [AttentionEntry]
    let working: [Working]

    init(
        today: ReadState<PagedList<JobRunsReturns>>, attention: [AttentionEntry],
        working: [Working]
    ) {
        if case .loaded(let list) = today {
            occurrences = list.pages.flatMap(\.occurrences)
            runs = Dictionary(
                list.pages.flatMap(\.runs).map { ($0.id, $0) },
                uniquingKeysWith: { _, newer in newer })
        } else {
            occurrences = []
            runs = [:]
        }
        self.attention = attention
        self.working = working
    }

    /// How the job stands, or nil when there is nothing to say.
    func outcome(of job: Job) -> JobsOutcome? {
        let entries = attention.filter { $0.job == job.id }
        if entries.contains(where: { $0.kind == .question }) {
            return JobsOutcome(.needs, "Needs you")
        }
        if let work = working.first(where: { $0.job?.job == job.id }) {
            return JobsOutcome(.work, "Running, step \(work.step)")
        }
        let mine = occurrences.filter { $0.job.job == job.id }
        if let ran = mine.first(where: { !jobsDidNotStart.contains($0.state) }) {
            return jobsOutcomeToday(ran, run: ran.run.flatMap { runs[$0] })
        }
        if entries.contains(where: { $0.kind == .failedRun }) {
            return JobsOutcome(.fail, "Failed")
        }
        if mine.contains(where: { $0.state == .refused }) {
            return JobsOutcome(.unknown, "Did not run today")
        }
        return job.enabled ? nil : JobsOutcome(.idle, "Paused")
    }
}

/// The states of an occurrence that started no run.
private let jobsDidNotStart: Set<OccurrenceState> = [.skipped, .refused]

/// How an occurrence of today that started a run went.
func jobsOutcomeToday(_ occurrence: Occurrence, run: Run?) -> JobsOutcome? {
    let late: AppWords = occurrence.late ? ", late" : ""
    switch occurrence.state {
    case .running: return JobsOutcome(.work, "Running")
    case .waiting: return JobsOutcome(.needs, "Needs you")
    case .failed: return JobsOutcome(.fail, "Failed today" + late)
    case .deliveryFailed: return JobsOutcome(.fail, "Not delivered today" + late)
    case .expired: return JobsOutcome(.unknown, "Closed unanswered today")
    case .ok: return jobsPassedToday(run?.verdict, late: late)
    default: return nil
    }
}

/// An occurrence that ran and reached the owner, by its check's verdict. A
/// pass counts as verified only from a check that verifies.
private func jobsPassedToday(_ verdict: Verdict?, late: AppWords) -> JobsOutcome {
    guard let verdict, verdict.outcome == .pass else {
        return JobsOutcome(.unknown, "Could not be checked today" + late)
    }
    return verdict.strength == .verifies
        ? JobsOutcome(.pass, "Verified today" + late)
        : JobsOutcome(.light, "Done today" + late)
}
