// The drawer of a run that could not be checked, opened from its card in
// Needs you. It says how the check went and why, and offers what moves the
// run out of Needs you: mark it as seen, run it again, or say whether it was
// right. Opening it alone moves nothing. `run.get` gives the run.

import Foundation
import LinkRecords
import Words

/// The drawer of a run that could not be checked.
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
    /// Whether the owner may still say whether it was right. A label is
    /// given once, and only where the service keeps the audit.
    public let labels: Bool
}

/// An act the drawer offers on a run that could not be checked.
public enum ActivityUncheckedAct: Sendable, Equatable {
    case markSeen, runAgain
}

/// The drawer for an unchecked run in Needs you, with what `run.get` gave.
@MainActor public func activityUncheckedState(
    _ entry: AttentionEntry, run read: ReadState<RunGetReturns>, store: Store, now: Date,
    zone: DrawingZone
) -> ActivityUncheckedState {
    let run: ActivityUncheckedRun =
        switch read {
        case .notAsked, .loading: .loading
        case .failed: .failed
        case .loaded(let answer):
            .read(uncheckedFacts(answer.run, audit: store.facts?.offers("audit") == true))
        }
    return ActivityUncheckedState(
        title: ActivityNames(store: store).title(of: entry, question: nil),
        when: activityMoment(entry.since.date, now: now, in: zone), run: run,
        opens: uncheckedOpens(entry))
}

/// A label is the audit's, so it is offered only while the service keeps
/// the audit.
private func uncheckedFacts(_ run: Run, audit: Bool) -> ActivityUncheckedFacts {
    let (mark, check) = activityCheck(run)
    // Seen once is enough; running it again is always open.
    let acts: [ActivityUncheckedAct] = run.seen ? [.runAgain] : [.markSeen, .runAgain]
    return ActivityUncheckedFacts(
        mark: mark, check: check, detail: run.detail, acts: acts,
        labels: audit && run.label == nil)
}

private func uncheckedOpens(_ entry: AttentionEntry) -> ActivityLink? {
    if let job = entry.job { return ActivityLink(route: .job(job), words: ActivityWords.openJob) }
    if let session = entry.session {
        return ActivityLink(route: .chat(session), words: ActivityWords.openChat)
    }
    return nil
}
