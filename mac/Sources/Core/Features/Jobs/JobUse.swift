// What a job's runs used against what one run may use, as its limits page
// draws it: the most any recent run used beside each limit, a fit of the
// limits to that record, and what the job did besides its runs.

import LinkRecords
import Words

/// What the limits page draws from the job's record.
public struct JobUseFacts: Sendable, Equatable {
    /// The line under the title.
    public let lead: AppWords
    /// Beside the steps: "Its largest run used 9".
    public let steps: AppWords?
    /// Beside the time: "Its largest run took 1 min 12 s".
    public let time: AppWords?
    /// Beside the money: "Its largest run cost $0.02".
    public let cost: AppWords?
    /// Limits fitted to the record, when there is one.
    public let fitted: JobLimits?
    /// The record's other counts, each with its words.
    public let counts: [JobUseCount]
}

/// One count of the record.
public struct JobUseCount: Sendable, Equatable {
    /// What was counted.
    public let name: AppWords
    /// How many.
    public let value: AppWords
}

/// The facts, from the job's use as the service added it up.
public func jobUseFacts(_ use: JobUseReturns) -> JobUseFacts {
    guard use.counted > 0 else {
        return JobUseFacts(
            lead: "What one run may use before it is stopped. It has no runs yet, so there is"
                + " nothing to fit its limits to.",
            steps: nil, time: nil, cost: nil, fitted: nil, counts: [])
    }
    let largest: AppWords =
        use.unpriced > 0 ? "Its largest priced run cost " : "Its largest run cost "
    return JobUseFacts(
        lead: "What one run may use before it is stopped, beside the most any of its last "
            + countWords(use.counted) + (use.counted == 1 ? " run" : " runs") + " used.",
        steps: "Its largest run used " + countWords(use.most.steps),
        time: "Its largest run took " + jobsTook(seconds: use.most.seconds),
        cost: largest + moneyWords(use.most.cost),
        fitted: jobsFitted(use.most), counts: jobUseCounts(use))
}

/// Limits with room over the most a run used: half as much again, rounded
/// up to 5 steps, a whole minute and 5 cents.
public func jobsFitted(_ most: RunUse) -> JobLimits {
    JobLimits(
        steps: jobsRoundedUp(most.steps * 3 / 2, to: 5),
        seconds: jobsRoundedUp(most.seconds * 3 / 2, to: 60),
        cost: jobsRoundedUp(most.cost * 3 / 2, to: 50_000))
}

/// "15 steps, 2 minutes, $0.05", less each limit the job has none of its own
/// of. With none at all it runs as "Settings" says.
public func jobsLimitsWords(_ limits: JobLimits) -> AppWords {
    let own = [
        limits.steps.map(jobsSteps), limits.seconds.map { jobsTook(seconds: $0) },
        limits.cost.map { moneyWords($0) },
    ].compactMap(\.self)
    return own.isEmpty ? jobsSameAsSettings : AppWords.joined(own, separator: ", ")
}

/// A limit the job has none of its own of.
public let jobsSameAsSettings: AppWords = "Same as Settings"

/// The value rounded up to a whole number of steps of the size given, and
/// never below one step.
private func jobsRoundedUp(_ value: Int, to size: Int) -> Int {
    max(size, (value + size - 1) / size * size)
}

private func jobUseCounts(_ use: JobUseReturns) -> [JobUseCount] {
    var counts = [JobUseCount(name: "Runs added up", value: countWords(use.counted))]
    if use.firstLooks > 0 {
        counts.append(JobUseCount(name: "Looked first", value: jobsTimes(use.firstLooks)))
    }
    if use.nothingNew > 0 {
        counts.append(
            JobUseCount(name: "Skipped, as nothing was new", value: jobsTimes(use.nothingNew)))
    }
    if use.unpriced > 0 {
        counts.append(
            JobUseCount(
                name: "Runs with no price, left out of the cost", value: countWords(use.unpriced)))
    }
    return counts
}

private func jobsTimes(_ count: Int) -> AppWords {
    count == 1 ? "Once" : countWords(count) + " times"
}
