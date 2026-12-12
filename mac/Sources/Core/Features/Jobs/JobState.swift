// One job's page: its name and whether it is on, what it does in the
// owner's words, when it runs and in which mode, and its runs. Everything
// the owner can set about it is behind Edit, so the page holds only the
// switch and "Run now".

import Foundation
import LinkRecords
import Words

/// What a job's page draws.
public enum JobState: Sendable, Equatable {
    /// The job is being read.
    case loading
    /// The job's read failed.
    case failed(ReadFailure)
    /// The job, and its runs as far as they are read.
    case loaded(JobFacts, runs: JobRunsList)
}

/// The job, as its page draws it.
public struct JobFacts: Sendable, Equatable {
    /// The job's name, its own string.
    public let name: RecordText
    /// Whether it runs on its schedule.
    public let on: Bool
    /// "On" or "Paused", beside the switch.
    public let onWords: AppWords
    /// What it does, in the owner's words.
    public let brief: MarkedText
    /// When it runs and what is next: "Every day at 14:15. Next: 15:00".
    public let when: JobsLine
    /// "Auto mode": the mode it runs in, since nobody watches it.
    public let mode: JobsLine
    /// The job as shown, sent with a press that turns it back on.
    public let jobHash: Hash
}

/// A job's runs, as far as they are read.
public enum JobRunsList: Sendable, Equatable {
    /// The first page is being read.
    case loading
    /// The first page failed.
    case failed(ReadFailure)
    /// The rows read so far, and whether there are more.
    case loaded([JobRunRow], more: MorePages)
}

/// The page of one job, from its read and its runs' list.
public func jobState(
    job: ReadState<JobGetReturns>, runs: ReadState<PagedList<JobRunsReturns>>, now: Date,
    zone: DrawingZone
) -> JobState {
    switch job {
    case .notAsked, .loading: return .loading
    case .failed(let failure): return .failed(failure)
    case .loaded(let answer):
        return .loaded(
            jobFacts(answer.job, now: now, zone: zone),
            runs: jobRunsList(runs, now: now, zone: zone))
    }
}

func jobFacts(_ job: Job, now: Date, zone: DrawingZone) -> JobFacts {
    JobFacts(
        name: RecordText(job.id.rawValue), on: job.enabled, onWords: job.enabled ? "On" : "Paused",
        brief: job.brief,
        when: jobsSchedule(job, ownerZone: zone) + jobsNext(job, now: now, zone: zone),
        mode: jobMode(job.mode),
        jobHash: job.jobHash)
}

/// The mode, as a chat's chip says it, then "mode".
private func jobMode(_ mode: PermissionMode) -> JobsLine {
    switch SharedWords.permissionMode.shown(mode) {
    case .words(let words): JobsLine(words + " mode")
    case .notKnown(let text): JobsLine([.record(text)]) + " mode"
    }
}

private func jobRunsList(
    _ runs: ReadState<PagedList<JobRunsReturns>>, now: Date, zone: DrawingZone
) -> JobRunsList {
    switch runs {
    case .notAsked, .loading: return .loading
    case .failed(let failure): return .failed(failure)
    case .loaded(let list):
        let occurrences = list.pages.flatMap(\.occurrences)
        let rows = jobRunRows(
            occurrences, runs: list.pages.flatMap(\.runs), now: now, zone: zone)
        return .loaded(rows, more: list.more)
    }
}
