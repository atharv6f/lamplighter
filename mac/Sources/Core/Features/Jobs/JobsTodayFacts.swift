// How a job stands today, for its row in the list: a question it asks, a run
// at work, then how today's newest occurrence that ran went, from the run
// ledger. A failure the owner has not looked at yet still marks the row after
// the day it happened, since it is in what needs the owner. The row then says
// how the job's newest run went, as the job's page does: the failure waits in
// Activity, but a later run may have gone well since.

import LinkRecords
import Words

/// What the list knows of today, gathered once for every row.
struct JobsTodayFacts {
    /// Today's occurrences, newest first, and the last run of each that ran.
    let occurrences: [Occurrence]
    let runs: [RunId: Run]
    let attention: [AttentionEntry]
    let working: [Working]
    /// For a job with a failure that waits, its newest run, once read.
    let newest: [JobId: (occurrence: Occurrence, run: Run?)]

    init(
        today: ReadState<PagedList<JobRunsReturns>>, attention: [AttentionEntry],
        working: [Working], lastRan: [JobId: ReadState<PagedList<JobRunsReturns>>]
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
        newest = lastRan.compactMapValues(jobsNewestRun)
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
            guard let newest = newest[job.id] else { return JobsOutcome(.fail, "Failed") }
            return jobRunOutcome(newest.occurrence, run: newest.run)
                ?? JobsOutcome(.fail, "Failed")
        }
        if mine.contains(where: { $0.state == .refused }) {
            return JobsOutcome(.unknown, "Did not run today")
        }
        return job.enabled ? nil : JobsOutcome(.idle, "Paused")
    }
}

/// The states of an occurrence that started no run.
private let jobsDidNotStart: Set<OccurrenceState> = [.skipped, .refused]

/// The jobs whose row the list reads the newest run of: those with a failed
/// run that waits for the owner.
public func jobsWithAFailureWaiting(_ attention: [AttentionEntry]) -> [JobId] {
    var seen: Set<JobId> = []
    return attention.filter { $0.kind == .failedRun }.compactMap(\.job).filter {
        seen.insert($0).inserted
    }
}

/// The read of a job's newest occurrences that started a run. A few, not
/// one, since the job's page leaves rehearsals out and so does the row.
public func jobsNewestRunParams(_ job: JobId) -> JobRunsParams {
    JobRunsParams(
        job: job, states: OccurrenceState.known.filter { !jobsDidNotStart.contains($0) },
        limit: 10)
}

/// The newest occurrence that ran, and its run, from that read: the first
/// one, as `job.runs` gives the newest first, that is not a rehearsal.
private func jobsNewestRun(_ read: ReadState<PagedList<JobRunsReturns>>)
    -> (occurrence: Occurrence, run: Run?)?
{
    guard case .loaded(let list) = read,
        let ran = list.pages.flatMap(\.occurrences).first(where: { !$0.job.rehearsal })
    else { return nil }
    let run = ran.run.flatMap { id in list.pages.flatMap(\.runs).first { $0.id == id } }
    return (ran, run)
}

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
