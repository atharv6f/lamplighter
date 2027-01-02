// One job's page: where it stands, what it last came to, what it did lately,
// what comes next, and in one sentence what it reads and what it asks before
// doing. Everything the owner can set about it is behind Change.

import Foundation
import LinkRecords
import Words

/// What a job's page draws.
public enum JobState: Sendable, Equatable {
    /// The job is being read.
    case loading
    /// The job's read failed.
    case failed(ReadFailure)
    /// It is a check, which has no page: its name, and the chat it lives in.
    case check(RecordText, chat: SessionId)
    /// The job, and its results as far as they are read.
    case loaded(JobFacts, results: JobResultsList)
}

/// The job, as its page draws it.
public struct JobFacts: Sendable, Equatable {
    /// The job's name.
    public let name: RecordText
    /// Where it stands, or that it is paused: the page's title. Nil while its
    /// times are not read, or none of those read tells.
    public let headline: JobsLine?
    /// The line under that.
    public let lead: JobsLine?
    /// Whether it goes on, waits to be resumed, or is over.
    public let going: JobGoing
    /// What the button says that lets the job go on. Nil for one that does, and
    /// for one with no time left, which only a change to it can start again.
    public let goesOnBy: AppWords?
    /// What comes next, soonest first. Nothing for a job that does not go on.
    public let coming: [JobComing]
    /// What it reads, and what it asks before doing.
    public let reaches: JobsLine
    /// The chat it was set up in, when a chat did and is still there.
    public let setUpIn: Route?
    /// The page or sheet it keeps up to date.
    public let keeps: JobKeeps?
    /// How the owner laid out its page. Nil while they haven't.
    public let layout: JobLayout?
    /// Whether how it is set up was ever changed, so that the last change can be
    /// undone.
    public let canUndo: Bool
    /// The job as shown, sent with a press that turns it back on or undoes its
    /// last change.
    public let jobHash: Hash
}

/// What a job keeps up to date.
public enum JobKeeps: Sendable, Equatable {
    /// It was deleted, and the job still has its name.
    case gone
    /// It stands on the job's page. A press on "Open" opens it whole: beside its
    /// chat, or on a page of its own once that chat is deleted.
    case there(ArtifactId, opens: Route)
}

/// Whether a job goes on.
public enum JobGoing: Sendable, Equatable {
    case on, paused, over
}

/// One thing that comes next in a job, beside its day.
public struct JobComing: Sendable, Equatable {
    /// "Tomorrow", "Wednesday", or "Any time" for new email.
    public let day: AppWords
    /// What happens then.
    public let line: JobsLine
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

    /// The run of the result the page shows, while the owner has not seen it and
    /// all it asks of them is to be read. Showing it is that.
    public func news(_ picked: OccurrenceKey?) -> RunId? { shown(picked)?.news }
}

/// The page of one job, from its read, its runs' list and the owner's accounts.
public func jobState(
    job: ReadState<JobGetReturns>, runs: ReadState<PagedList<JobRunsReturns>>,
    accounts: [Connector], sessions: [SessionId: Session], now: Date, zone: DrawingZone
) -> JobState {
    switch job {
    case .notAsked, .loading: return .loading
    case .failed(let failure): return .failed(failure)
    case .loaded(let answer):
        if let chat = checkHome(answer.job) { return .check(jobsName(answer.job), chat: chat) }
        return .loaded(
            jobFacts(
                answer, stands: jobStandsNow(answer.job, runs), accounts: accounts,
                sessions: sessions, now: now, zone: zone),
            results: jobResultsList(runs, now: now, zone: zone))
    }
}

func jobFacts(
    _ answer: JobGetReturns, stands: JobStands?, accounts: [Connector],
    sessions: [SessionId: Session], now: Date, zone: DrawingZone
) -> JobFacts {
    let job = answer.job
    let going: JobGoing =
        jobIsOver(job, now: now, zone: zone) ? .over : job.enabled ? .on : .paused
    return JobFacts(
        name: jobsName(job),
        headline: going == .paused
            ? JobsLine(jobPaused(job, now: now, zone: zone)) : stands?.headline,
        lead: going == .paused ? JobsLine(jobPausedLead(job)) : stands?.line,
        going: going, goesOnBy: jobGoesOnBy(job, going),
        coming: going == .on ? jobComing(job, now: now, zone: zone) : [],
        reaches: jobReaches(job, accounts: accounts),
        setUpIn: jobSetUpIn(job, sessions: sessions), keeps: jobKeeps(job, answer.kept),
        layout: job.layout,
        canUndo: answer.lastChange != nil, jobHash: job.jobHash)
}

private func jobKeeps(_ job: Job, _ kept: ListedArtifact?) -> JobKeeps? {
    guard job.keeps != nil else { return nil }
    return kept.map { .there($0.artifact.id, opens: $0.opens) } ?? .gone
}

private func jobGoesOnBy(_ job: Job, _ going: JobGoing) -> AppWords? {
    switch going {
    case .on: nil
    case .paused: JobsWords.resume
    case .over: jobRunsOnce(job) ? nil : JobsWords.startAgain
    }
}

/// What a paused job waits for.
private func jobPausedLead(_ job: Job) -> AppWords {
    job.pausedUntil == nil
        ? "It won't do anything until you press Resume."
        : "It goes on by itself that day, or when you press Resume."
}

/// What the job said comes next, then its own next time. What is past is left
/// out: the run that wrote it may be days old.
private func jobComing(_ job: Job, now: Date, zone: DrawingZone) -> [JobComing] {
    let today = jobsStartOfDay(now, in: zone)
    var dated: [(day: Date, line: JobsLine)] = []
    var undated: [JobComing] = []
    for step in job.standing?.next ?? [] {
        let line = JobsLine([.record(RecordText(step.text.text))])
        guard let written = step.date else {
            undated.append(JobComing(day: "Later", line: line))
            continue
        }
        if let day = jobsDate(written, in: zone), day >= today { dated.append((day, line)) }
    }
    if let next = job.nextDue?.date {
        dated.append((next, JobsLine("The next one, at " + clockTime(next, in: zone))))
    }
    let coming = dated.sorted { $0.day < $1.day }.map {
        JobComing(day: jobsDay($0.day, now: now, zone: zone), line: $0.line)
    }
    let onEmail =
        jobsStartsOnEmail(job)
        ? [JobComing(day: "Any time", line: JobsLine("When new email arrives"))] : []
    return coming + onEmail + undated
}

/// Where the job stands, or nil while that is not known. Only a list read to its
/// end says that the job never ran.
private func jobStandsNow(
    _ job: Job, _ runs: ReadState<PagedList<JobRunsReturns>>
) -> JobStands? {
    if let stands = jobStands(job, last: jobLastResult(runs)) { return stands }
    guard case .loaded(let list) = runs, list.more == .end else { return nil }
    return .notRunYet
}

/// The job's newest time that is over, as the page of jobs reads it too.
private func jobLastResult(_ runs: ReadState<PagedList<JobRunsReturns>>) -> JobLastResult? {
    guard case .loaded(let list) = runs else { return nil }
    let newest = list.pages.flatMap(\.occurrences).first {
        !$0.job.rehearsal && ![.running, .waiting, .skipped].contains($0.state)
    }
    return newest.map { newest in
        JobLastResult(
            occurrence: newest,
            run: list.pages.flatMap(\.runs).first { $0.id == newest.run })
    }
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
