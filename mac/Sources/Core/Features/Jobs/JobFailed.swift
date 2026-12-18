// A job's last run that failed, as its page draws it: each try with its
// check's verdict, what they cost together, and the reply that reached the
// owner marked as failed. A failed check gets at most two repairs, each one
// more try, so the tries are the runs of the occurrence's own chat, which
// its timeline brings with its items.

import Foundation
import LinkRecords
import Words

/// What a job's page draws for its last run that failed.
public struct JobFailedFacts: Sendable, Equatable {
    /// "What it tried, today at 09:00", over the tries.
    public let heading: AppWords
    /// The line over it all: how many repairs it had, that its reply was
    /// marked as failed, and whether it changed anything.
    public let notice: AppWords
    /// Each try, the first one first.
    public let tries: [JobTryRow]
    /// What the tries cost together, when every one has a price.
    public let cost: AppWords?
    /// The reply that reached the owner, marked as failed.
    public let reply: MarkedText?
}

/// One try of a failed run.
public struct JobTryRow: Sendable, Equatable {
    /// When it started.
    public let when: AppWords
    /// "First try", "Repair 1, moved up a model".
    public let who: AppWords
    /// What its check found, in the check's own words, or the run's line.
    public let text: MarkedText?
    /// Its check's verdict.
    public let outcome: JobsOutcome
}

/// The failed run's facts, from its occurrence and its chat's items and
/// runs as the timeline gave them.
public func jobFailedFacts(
    _ occurrence: Occurrence, items: [Item], runs: [Run], now: Date, zone: DrawingZone
) -> JobFailedFacts {
    let tries = runs.sorted { $0.attempt < $1.attempt }
    let costs = tries.map { $0.totals?.cost }
    let cost: AppWords? =
        costs.contains(nil) || costs.isEmpty
        ? nil : moneyWords(costs.compactMap(\.self).reduce(0, +))
    let reply = items.reversed().lazy.compactMap { item -> MarkedText? in
        if case .reply(let reply) = item { return reply.text }
        return nil
    }.first
    let due = occurrence.dueAt.date
    let today = jobsDaysApart(from: now, to: due, in: zone) == 0
    let day: AppWords = today ? "today" : "on " + dayAndMonth(due, in: zone)
    let run: AppWords = today ? "Today's run" : "The run " + day
    return JobFailedFacts(
        heading: "What it tried, " + day + " at " + clockTime(due, in: zone),
        notice: jobFailedNotice(run, tries: occurrence.tries, runs: tries),
        tries: tries.map { jobTryRow($0, zone: zone) }, cost: cost, reply: reply)
}

/// "Today's run failed after 2 repairs. The reply reached you marked as
/// failed, never as done. It changed nothing, so there is nothing to undo."
private func jobFailedNotice(_ run: AppWords, tries: Int, runs: [Run]) -> AppWords {
    let repairs = tries - 1
    let first: AppWords =
        switch repairs {
        case ...0: run + " failed."
        case 1: run + " failed after 1 repair."
        default: run + " failed after " + countWords(repairs) + " repairs."
        }
    let changes = runs.map(\.changes).reduce(0, +)
    let undo: AppWords =
        changes == 0
        ? " It changed nothing, so there is nothing to undo."
        : " It made " + countWords(changes) + (changes == 1 ? " change." : " changes.")
    return first + " The reply reached you marked as failed, never as done." + undo
}

private func jobTryRow(_ run: Run, zone: DrawingZone) -> JobTryRow {
    let attempt: AppWords = run.attempt <= 1 ? "First try" : "Repair " + countWords(run.attempt - 1)
    let who = run.totals?.movedUp == true ? attempt + ", moved up a model" : attempt
    return JobTryRow(
        when: clockTime(run.startedAt.date, in: zone), who: who,
        text: run.verdict?.evidence.first?.text ?? run.detail,
        outcome: jobTryOutcome(run.verdict))
}

private func jobTryOutcome(_ verdict: Verdict?) -> JobsOutcome {
    switch verdict?.outcome {
    case .pass: JobsOutcome(.pass, "Check passed")
    case .fail: JobsOutcome(.fail, "Check failed")
    default: JobsOutcome(.unknown, "Could not be checked")
    }
}

/// The job's last occurrence that ran or was refused, when it failed: the
/// page then shows what it tried. A rehearsal and the times that were
/// skipped do not count.
public func jobLastFailed(_ occurrences: [Occurrence]) -> Occurrence? {
    let last = occurrences.first { $0.state != .skipped && !$0.job.rehearsal }
    return last?.state == .failed ? last : nil
}
