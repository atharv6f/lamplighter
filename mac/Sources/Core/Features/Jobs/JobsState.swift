// The page of jobs: the timeline of what ran today and what is to come, then
// the jobs with nothing to come. A draft the owner filled in and left before
// reading its check stays here, not saved, from the press that sent it. The page has no controls of its
// own: pausing is on the job's page.

import Foundation
import LinkRecords
import Words

/// The list's rows, or where its read stands.
public enum JobsList: Sendable, Equatable {
    case loading
    case failed(ReadFailure)
    /// The timeline, the jobs that wait for new email, those with nothing to
    /// come, and the drafts.
    case loaded(
        days: [JobsTimelineDay], onEmail: [JobsRow], resting: [JobsRow], drafts: [JobsDraftRow])
}

/// A job with nothing to come, as the list shows it.
public struct JobsRow: Sendable, Equatable {
    /// The job, which the row opens.
    public let job: JobId
    /// Its name.
    public let name: RecordText
    /// When it runs, whether it is private, and that it is paused.
    public let detail: JobsLine
}

/// A draft not saved yet, as the list shows it.
public struct JobsDraftRow: Sendable, Equatable {
    /// The draft's id, or that of the long work that makes it.
    public let draft: String
    /// The page it is saved on, which the row opens: the job's own for a
    /// change to one, else a new job's form.
    public let opens: Route
    /// The name the job would have.
    public let name: RecordText
    /// Why it is not in force.
    public let words: AppWords
    /// Whether the service holds it, so it can be deleted there. The form of
    /// one whose check is still being drafted is only in the app.
    public let isHeld: Bool

    /// Whether it changes a job rather than makes one.
    public var isChange: Bool {
        if case .jobEdit = opens { true } else { false }
    }
}

/// The list from `job.list`, today's pages of `job.runs`, and what is open and
/// at work in the store, with the rows of the forms `left` while their check is
/// drafted. Nothing is listed until all are read, so a row never
/// moves under the pointer.
@MainActor public func jobsListState(
    list: ReadState<JobListReturns>, today: ReadState<PagedList<JobRunsReturns>>,
    left: [JobsDraftRow], store: Store, now: Date, zone: DrawingZone
) -> JobsList {
    switch (list, today.whole()) {
    case (.failed(let failure), _), (_, .failed(let failure)):
        return .failed(failure)
    case (.loaded(let answer), .loaded(let pages)):
        let facts = JobsTimelineFacts(
            jobs: answer.jobs, today: pages, store: store, now: now, zone: zone)
        return .loaded(
            days: jobsTimeline(facts), onEmail: jobsOnEmail(facts), resting: jobsResting(facts),
            drafts: answer.drafts.compactMap { jobsDraftRow($0, jobs: answer.jobs) } + left)
    default:
        return .loading
    }
}

/// The jobs with nothing to come: the paused ones, and those whose one time is
/// past, once their run of today no longer has a row.
private func jobsResting(_ facts: JobsTimelineFacts) -> [JobsRow] {
    let ranToday = Set(facts.occurrences.filter { !$0.job.rehearsal }.map(\.job.job))
    return facts.jobs.filter { job in
        guard job.enabled else { return true }
        return job.nextDue == nil && !jobsStartsOnEmail(job) && !ranToday.contains(job.id)
    }.map { jobsRow($0, facts) }
}

/// The jobs that only new email starts. They are always to come, at no known
/// time, so the timeline has no place for them until they run.
private func jobsOnEmail(_ facts: JobsTimelineFacts) -> [JobsRow] {
    facts.jobs.filter { $0.enabled && $0.nextDue == nil && jobsStartsOnEmail($0) }
        .map { jobsRow($0, facts) }
}

private func jobsRow(_ job: Job, _ facts: JobsTimelineFacts) -> JobsRow {
    JobsRow(
        job: job.id, name: jobsName(job.id),
        detail: jobsDetail(job, now: facts.now, zone: facts.zone))
}

/// "Every day at 2:00 AM. Private. Next: tomorrow 2:00 AM", or "Paused" in place
/// of what is next.
func jobsDetail(_ job: Job, now: Date, zone: DrawingZone) -> JobsLine {
    let line = jobsSchedule(job, ownerZone: zone)
    return (job.private ? line + ". Private" : line) + jobsNext(job, now: now, zone: zone)
}

/// What a line about a job ends with: ". Next: tomorrow 2:15 PM", ". Paused",
/// or nothing when no time is due.
func jobsNext(_ job: Job, now: Date, zone: DrawingZone) -> AppWords {
    guard job.enabled else { return ". Paused" }
    guard let next = job.nextDue else { return "" }
    return ". Next: " + jobsWhen(next.date, now: now, zone: zone)
}

/// Why a new job's draft waits.
private func jobsDraftWords(_ draft: JobDraft) -> AppWords {
    if draft.hasNoCheckOfItsOwn { return "Not saved" }
    return draft.checkText == nil
        ? "Not saved: its check is being drafted" : "Not saved: check not read yet"
}

/// The row of a draft, or nil for a change that can't be saved any more.
private func jobsDraftRow(_ draft: JobDraft, jobs: [Job]) -> JobsDraftRow? {
    let name = jobsName(draft.job.id)
    if draft.replaces != nil {
        guard jobsCanSaveChange(draft, to: jobs) else { return nil }
        return JobsDraftRow(
            draft: draft.draft, opens: .jobEdit(draft.job.id), name: name,
            words: "A change that isn't saved", isHeld: true)
    }
    return JobsDraftRow(
        draft: draft.draft, opens: .jobForm(draft: draft.draft), name: name,
        words: jobsDraftWords(draft),
        isHeld: true)
}
