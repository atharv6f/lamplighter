// The drawer of a job that is due next, opened from its card in Up next. It
// says when the job is due and what kind of job it is, and offers its three
// acts: run it now, skip this one time, or pause it. The board's answer
// gives the time; `job.get` gives the job.

import Foundation
import LinkRecords
import Words

/// The drawer of a job that is due next.
public struct ActivityUpNextState: Sendable, Equatable {
    /// The job's name.
    public let title: RecordText
    /// "Up next, at 15:00", or "Skipped by you, at 15:00".
    public let due: AppWords
    /// The job, once read.
    public let job: ActivityUpNextJob
    /// The job's own page.
    public let opensJob: Route
}

/// What the drawer has of the job.
public enum ActivityUpNextJob: Sendable, Equatable {
    /// `job.get` has not answered.
    case loading
    /// It could not be read; "Try again" asks again.
    case failed
    /// The job.
    case read(ActivityUpNextFacts)
}

/// What the drawer says of a job it read, and the acts it offers.
public struct ActivityUpNextFacts: Sendable, Equatable {
    /// "A job. It looks at 3 pages first, which is free, and starts a run
    /// only if one changed."
    public let about: AppWords
    /// Its permission mode.
    public let mode: ShownValue
    /// Where its result goes.
    public let replies: ShownValue
    /// The acts offered, in the order they are drawn.
    public let acts: [ActivityUpNextAct]
    /// What skipping and pausing do, under the acts.
    public let actsNote: AppWords
}

/// An act the drawer offers on a job that is due next.
public enum ActivityUpNextAct: Sendable, Equatable {
    case runNow, skip, pause
}

/// The drawer for a due time, with what `job.get` gave.
public func activityUpNextState(
    _ due: DueTime, job read: ReadState<JobGetReturns>, now: Date, zone: DrawingZone
) -> ActivityUpNextState {
    let when = activityDueInSentence(due.at.date, now: now, in: zone)
    let job: ActivityUpNextJob =
        switch read {
        case .notAsked, .loading: .loading
        case .failed: .failed
        case .loaded(let answer): .read(upNextFacts(answer.job, due: due, zone: zone))
        }
    return ActivityUpNextState(
        title: RecordText(due.job.job.rawValue),
        due: (due.skipped ? ActivityWords.skippedByYou : ActivityWords.upNext) + ", " + when,
        job: job, opensJob: .job(due.job.job))
}

private func upNextFacts(_ job: Job, due: DueTime, zone: DrawingZone) -> ActivityUpNextFacts {
    // A paused job runs only when the owner asks; one time cannot be
    // skipped twice.
    var acts: [ActivityUpNextAct] = [.runNow]
    if job.enabled && !due.skipped { acts.append(.skip) }
    if job.enabled { acts.append(.pause) }
    let time = clockTime(due.at.date, in: zone)
    return ActivityUpNextFacts(
        about: activityJobAbout(job),
        mode: SharedWords.permissionMode.shown(job.mode),
        replies: ActivityWords.replyPlace.shown(job.replyPlace),
        acts: acts,
        actsNote: "Skip this one leaves the \(time) time out and keeps the job on. "
            + "Pause stops every time until you turn it on again.")
}

/// What a job is, in a sentence or two: whether it is private, and whether
/// it takes a free look before it starts a run.
public func activityJobAbout(_ job: Job) -> AppWords {
    let kind: AppWords = job.private ? "A private job." : "A job."
    guard let look = job.firstLook else { return kind }
    switch look.addresses.count {
    case 0:
        return kind + " It takes a free look first, and starts a run only if something is new."
    case 1:
        return kind + " It looks at one page first, which is free, and starts a run only if it "
            + "changed."
    case let count:
        return kind + " It looks at \(countWords(count)) pages first, which is free, and starts "
            + "a run only if one changed."
    }
}
