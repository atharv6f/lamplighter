// The drawer of a run that could not be checked, opened from its card in
// Needs you. It says how the check went and why, and offers what moves the
// run out of Needs you: mark it as seen, run it again, or say whether it was
// right. Opening it alone moves nothing. `run.get` gives the run.
//
// A failed run opens here too: it says how the run failed and offers to
// mark it as seen or run it again. A failed run of a job that was since
// removed offers only to mark it as seen, since that job cannot run again.

import Foundation
import LinkRecords
import Words

/// The drawer of a run that failed or could not be checked.
public struct ActivityUncheckedState: Sendable, Equatable {
    /// The job's or the chat's name.
    public let title: ActivityName
    /// When it waits since, after the title: "Tue 21:00".
    public let when: AppWords
    /// The run, once read.
    public let run: ActivityUncheckedRun
    /// The link to the job's page, or the chat's.
    public let opens: ActivityLink?
}

/// A link at a drawer's foot to another page.
public struct ActivityLink: Sendable, Equatable {
    /// The page.
    public let route: Route
    /// The link's words.
    public let words: AppWords
}

/// What the drawer has of the run.
public enum ActivityUncheckedRun: Sendable, Equatable {
    /// `run.get` has not answered.
    case loading
    /// It could not be read; "Try again" asks again.
    case failed
    /// The run.
    case read(ActivityUncheckedFacts)
}

/// What the drawer says of a run it read, and what it offers.
public struct ActivityUncheckedFacts: Sendable, Equatable {
    /// The dot of how its check went.
    public let mark: ActivityMark
    /// How its check went: "Not checked".
    public let check: AppWords
    /// The service's sentence for how it ended, when it has one.
    public let detail: MarkedText?
    /// The acts offered, in the order they are drawn.
    public let acts: [ActivityUncheckedAct]
    /// What the acts do, under them.
    public let note: AppWords
    /// Whether the owner may still say whether it was right. A label is
    /// given once, and only where the service keeps the audit.
    public let labels: Bool
}

/// An act the drawer offers on a run that failed or could not be checked.
public enum ActivityUncheckedAct: Sendable, Equatable {
    case markSeen, runAgain
}

/// The drawer for a run in Needs you that failed or could not be checked,
/// with what `run.get` gave, and the jobs in force once `job.list` has said
/// which they are. Until it has, a job's failed run links to its job and is
/// not offered to run again, which the service would refuse if the job was
/// removed.
@MainActor public func activityUncheckedState(
    _ entry: AttentionEntry, run read: ReadState<RunGetReturns>, store: Store, now: Date,
    zone: DrawingZone, jobsInForce: Set<JobId>? = nil
) -> ActivityUncheckedState {
    let failed = entry.kind == .failedRun
    let removed = failed && entry.job.map { jobsInForce?.contains($0) == false } == true
    // A chat's run can always run again; a job's only once it is known to
    // be in force.
    let again: [ActivityUncheckedAct] =
        entry.job.map { jobsInForce?.contains($0) == true } ?? true ? [.runAgain] : []
    let run: ActivityUncheckedRun =
        switch read {
        case .notAsked, .loading: .loading
        case .failed: .failed
        case .loaded(let answer) where removed:
            .read(removedJobsFacts(answer.run))
        case .loaded(let answer) where failed:
            .read(failedFacts(answer.run, again: again))
        case .loaded(let answer) where entry.kind == .unfinishedRun:
            .read(unfinishedFacts(answer.run, missing: entry.said, again: again))
        case .loaded(let answer):
            .read(uncheckedFacts(answer.run, audit: store.facts?.offers("audit") == true))
        }
    return ActivityUncheckedState(
        title: ActivityNames(store: store).title(of: entry, question: nil),
        when: activityMoment(entry.since.date, now: now, in: zone), run: run,
        opens: removed ? removedJobsOpens(entry) : uncheckedOpens(entry))
}

/// A label is the audit's, so it is offered only while the service keeps
/// the audit.
private func uncheckedFacts(_ run: Run, audit: Bool) -> ActivityUncheckedFacts {
    let (mark, check) = activityCheck(run)
    // Seen once is enough; running it again is always open.
    let acts: [ActivityUncheckedAct] = run.seen ? [.runAgain] : [.markSeen, .runAgain]
    return ActivityUncheckedFacts(
        mark: mark, check: check, detail: run.detail, acts: acts,
        note: ActivityWords.uncheckedNote, labels: audit && run.label == nil)
}

/// A failed run: how it failed, "Mark as seen" until it is, and then the
/// acts `again` holds. A failed run is no audit's, so it takes no label.
private func failedFacts(_ run: Run, again: [ActivityUncheckedAct]) -> ActivityUncheckedFacts {
    let (mark, check) = failedCheck(run)
    return ActivityUncheckedFacts(
        mark: mark, check: check, detail: run.detail,
        acts: (run.seen ? [] : [.markSeen]) + again, note: ActivityWords.failedNote,
        labels: false)
}

/// A job's run that said it couldn't finish, with what it said was missing.
/// Its check may have passed, as it read only the reply, so how the check
/// went is left out.
private func unfinishedFacts(
    _ run: Run, missing: MarkedText?, again: [ActivityUncheckedAct]
) -> ActivityUncheckedFacts {
    ActivityUncheckedFacts(
        mark: .needs, check: ActivityWords.couldNotFinish, detail: missing,
        acts: (run.seen ? [] : [.markSeen]) + again, note: ActivityWords.failedNote,
        labels: false)
}

/// A run that failed before any check judged it has no verdict, and is
/// said as failed, never as still running.
private func failedCheck(_ run: Run) -> (ActivityMark, AppWords) {
    run.verdict == nil ? (.fail, ActivityWords.failed) : activityCheck(run)
}

/// A removed job's failed run: how it failed, and only "Mark as seen", as
/// the job cannot run again. A failed run is no audit's, so it takes no
/// label.
private func removedJobsFacts(_ run: Run) -> ActivityUncheckedFacts {
    let (mark, check) = failedCheck(run)
    return ActivityUncheckedFacts(
        mark: mark, check: check, detail: run.detail,
        acts: run.seen ? [] : [.markSeen], note: ActivityWords.removedJobsRunNote, labels: false)
}

/// A removed job has no page, so the drawer opens its run's chat.
private func removedJobsOpens(_ entry: AttentionEntry) -> ActivityLink? {
    entry.session.map { ActivityLink(route: .chat($0), words: ActivityWords.openChat) }
}

private func uncheckedOpens(_ entry: AttentionEntry) -> ActivityLink? {
    if let job = entry.job { return ActivityLink(route: .job(job), words: ActivityWords.openJob) }
    if let session = entry.session {
        return ActivityLink(route: .chat(session), words: ActivityWords.openChat)
    }
    return nil
}
