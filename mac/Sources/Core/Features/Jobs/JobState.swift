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
    /// The job, and its results as far as they are read.
    case loaded(JobFacts, results: JobResultsList)
}

/// The job, as its page draws it.
public struct JobFacts: Sendable, Equatable {
    /// The job's name, in words.
    public let name: RecordText
    /// Whether it runs on its schedule.
    public let on: Bool
    /// "On" or "Paused", beside the switch.
    public let onWords: AppWords
    /// What it does, in the owner's words.
    public let brief: MarkedText
    /// When it runs and what is next: "Every day at 2:15 PM. Next: 3:00 PM".
    public let when: JobsLine
    /// "Auto mode": the mode it runs in, since nobody watches it.
    public let mode: JobsLine
    /// The skill it works by, when it has one.
    public let skill: JobSkill?
    /// The chat it was set up in, when a chat did and is still there.
    public let setUpIn: JobSetUpIn?
    /// The job as shown, sent with a press that turns it back on.
    public let jobHash: Hash
}

/// A job's results, as far as they are read.
public enum JobResultsList: Sendable, Equatable {
    /// The first page is being read.
    case loading
    /// The first page failed.
    case failed(ReadFailure)
    /// The results read so far, what it did since the newest, and whether
    /// there are more to read.
    case loaded([JobResult], quietSince: AppWords?, more: MorePages)

    /// The result the page shows: the one picked by its time's key, or else
    /// the newest.
    public func shown(_ picked: OccurrenceKey?) -> JobResult? {
        guard case .loaded(let results, _, _) = self else { return nil }
        return results.first { $0.key == picked } ?? results.first
    }
}

/// The page of one job, from its read and its runs' list.
public func jobState(
    job: ReadState<JobGetReturns>, runs: ReadState<PagedList<JobRunsReturns>>,
    sessions: [SessionId: Session], now: Date, zone: DrawingZone
) -> JobState {
    switch job {
    case .notAsked, .loading: return .loading
    case .failed(let failure): return .failed(failure)
    case .loaded(let answer):
        return .loaded(
            jobFacts(answer.job, sessions: sessions, now: now, zone: zone),
            results: jobResultsList(runs, now: now, zone: zone))
    }
}

func jobFacts(
    _ job: Job, sessions: [SessionId: Session], now: Date, zone: DrawingZone
) -> JobFacts {
    JobFacts(
        name: jobsName(job.id), on: job.enabled, onWords: job.enabled ? "On" : "Paused",
        brief: job.brief,
        when: jobsSchedule(job, ownerZone: zone) + jobsNext(job, now: now, zone: zone),
        mode: jobsCardMode(job.mode) + " mode",
        skill: jobSkill(job), setUpIn: jobSetUpIn(job, sessions: sessions),
        jobHash: job.jobHash)
}

private func jobResultsList(
    _ runs: ReadState<PagedList<JobRunsReturns>>, now: Date, zone: DrawingZone
) -> JobResultsList {
    switch runs {
    case .notAsked, .loading: return .loading
    case .failed(let failure): return .failed(failure)
    case .loaded(let list):
        return .loaded(
            jobResults(list.pages, now: now, zone: zone),
            quietSince: jobQuietSince(list.pages, now: now, zone: zone), more: list.more)
    }
}
