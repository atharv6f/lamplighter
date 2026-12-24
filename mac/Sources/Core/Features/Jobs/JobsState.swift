// The list of jobs: each job with when it runs, what is next, and how it
// stands today, a job that needs the owner or failed first. A draft the owner
// filled in and left before reading its check stays here, not saved. The list
// has no controls of its own: pausing is on the job's page.

import Foundation
import LinkRecords
import Words

/// What the list of jobs draws.
public struct JobsState: Sendable, Equatable {
    /// What is wrong with the jobs file, when it did not load. The jobs of
    /// its last good read stay in force and are listed under it.
    public let problem: MarkedText?
    /// The list, or where its read stands.
    public let list: JobsList
}

/// The list's rows, or where its read stands.
public enum JobsList: Sendable, Equatable {
    case loading
    case failed(ReadFailure)
    /// The jobs and the drafts. Both empty is a list with nothing in it yet.
    case loaded(jobs: [JobsRow], drafts: [JobsDraftRow])
}

/// A job as the list shows it.
public struct JobsRow: Sendable, Equatable {
    /// The job, which the row opens.
    public let job: JobId
    /// Its name.
    public let name: RecordText
    /// When it runs, whether it is private, and what is next.
    public let detail: JobsLine
    /// How it stands today, when there is something to say.
    public let outcome: JobsOutcome?
}

/// A draft not saved yet, as the list shows it.
public struct JobsDraftRow: Sendable, Equatable {
    /// The draft's id.
    public let draft: String
    /// The page it is saved on, which the row opens: the job's own for a
    /// change to one, else a new job's form.
    public let opens: Route
    /// The name the job would have.
    public let name: RecordText
    /// Why it is not in force.
    public let words: AppWords
}

/// The list of jobs from `job.list`, how each stands from today's page of
/// `job.runs`, and what needs the owner and what is working from the store.
/// A job with a failure that waits says how its newest run went, from its
/// own read of `job.runs` in `lastRan`.
@MainActor public func jobsState(
    list: ReadState<JobListReturns>, today: ReadState<PagedList<JobRunsReturns>>,
    store: Store, now: Date, zone: DrawingZone,
    lastRan: [JobId: ReadState<PagedList<JobRunsReturns>>] = [:]
) -> JobsState {
    switch list {
    case .notAsked, .loading:
        return JobsState(problem: nil, list: .loading)
    case .failed(let failure):
        return JobsState(problem: nil, list: .failed(failure))
    case .loaded(let answer):
        let facts = JobsTodayFacts(
            today: today, attention: store.attention, working: store.status?.working ?? [],
            lastRan: lastRan)
        let rows = answer.jobs.map { job in
            JobsRow(
                job: job.id, name: RecordText(job.id.rawValue),
                detail: jobsDetail(job, now: now, zone: zone),
                outcome: facts.outcome(of: job))
        }
        return JobsState(
            problem: answer.problem,
            list: .loaded(
                jobs: jobsFirstWhatNeedsTheOwner(rows),
                drafts: answer.drafts.compactMap { draft in
                    jobsDraftRow(draft, jobs: answer.jobs)
                }))
    }
}

/// "Every day at 02:00. Private. Next: tomorrow 02:00", or "Paused" in place
/// of what is next.
func jobsDetail(_ job: Job, now: Date, zone: DrawingZone) -> JobsLine {
    let line = jobsSchedule(job, ownerZone: zone)
    return (job.private ? line + ". Private" : line) + jobsNext(job, now: now, zone: zone)
}

/// What a line about a job ends with: ". Next: tomorrow 14:15", ". Paused",
/// or nothing when no time is due.
func jobsNext(_ job: Job, now: Date, zone: DrawingZone) -> AppWords {
    guard job.enabled else { return ". Paused" }
    guard let next = job.nextDue else { return "" }
    return ". Next: " + jobsWhen(next.date, now: now, zone: zone)
}

/// The rows of jobs that need the owner or failed, then the rest, each part
/// in the jobs file's order.
func jobsFirstWhatNeedsTheOwner(_ rows: [JobsRow]) -> [JobsRow] {
    let first = rows.filter { [.needs, .fail].contains($0.outcome?.mark) }
    return first + rows.filter { ![.needs, .fail].contains($0.outcome?.mark) }
}

/// The row of a draft, or nil for a change that can't be saved any more.
private func jobsDraftRow(_ draft: JobDraft, jobs: [Job]) -> JobsDraftRow? {
    let name = RecordText(draft.job.id.rawValue)
    if draft.replaces != nil {
        guard jobsCanSaveChange(draft, to: jobs) else { return nil }
        return JobsDraftRow(
            draft: draft.draft, opens: .jobEdit(draft.job.id), name: name,
            words: "A change that isn't saved")
    }
    return JobsDraftRow(
        draft: draft.draft, opens: .jobForm(draft: draft.draft), name: name,
        words: draft.checkText == nil
            ? "Not saved: its check is being drafted" : "Not saved: check not read yet")
}
