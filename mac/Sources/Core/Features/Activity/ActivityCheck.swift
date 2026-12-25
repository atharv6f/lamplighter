// How a run's check went, as the activity pages say it: a dot and its words.

import LinkRecords
import Words

/// The dot before a run's line. Each says the same as the line's words.
public enum ActivityMark: Sendable, Equatable {
    /// A pass whose check verifies.
    case pass
    /// A pass whose check shows only that nothing obvious went wrong.
    case light
    /// Failed.
    case fail
    /// Not checked, or skipped.
    case unknown
    /// Waits for the owner.
    case needs
    /// Working now.
    case work
    /// Still to come.
    case idle
}

/// How a run's check went, as a dot and its words. Only a pass is
/// ever said as done.
public func activityCheck(_ run: Run) -> (ActivityMark, AppWords) {
    guard let verdict = run.verdict else { return (.work, ActivityWords.stillRunning) }
    switch (verdict.outcome, verdict.strength) {
    case (.pass, .verifies): return (.pass, ActivityWords.verified)
    case (.pass, _) where verdict.check == builtInCheck:
        // That check saw only that each change happened, so the words say
        // what the run did and nothing of a check.
        return (.light, whatItDid(run))
    case (.pass, _): return (.light, ResultWords.checkPassed)
    case (.fail, _): return (.fail, ActivityWords.failed)
    default:
        return (.unknown, run.seen ? ActivityWords.notCheckedSeen : ActivityWords.notChecked)
    }
}

private func whatItDid(_ run: Run) -> AppWords {
    if run.changes > 0 { return ActivityWords.changes(run.changes) }
    return run.job == nil ? ActivityWords.answered : ActivityWords.ran
}
