// What the app says of how a run came out, and when it says nothing.
//
// Every run is checked, and most checks can only show that each change
// happened, never that the work is right. A word for that under every reply
// would be the same word each time, so it is said only when it tells the
// owner something: a check that tested the work passed, a change failed or
// may not have happened, the run did not finish, or the reply claims a
// change the record does not hold. Saying nothing claims nothing.

import LinkRecords
import Words

/// How a result's dot looks, beside its words.
public enum VerdictLook: Sendable, Equatable {
    /// A pass from a check that was itself tested.
    case pass
    /// A pass from a check that only rules out plain mistakes.
    case light
    /// Something failed.
    case fail
    /// The run was cut short, so nothing says how it came out.
    case unknown
    /// What the reply says may not be what happened, so the owner should
    /// look.
    case doubt
}

/// Why a result reads as it does.
public enum ResultReason: Sendable, Equatable {
    /// The app's own sentence.
    case words(AppWords)
    /// What the check saw first, in its own words.
    case evidence(MarkedText)
}

/// How a run came out, when there is something to say of it.
public struct RunResult: Sendable, Equatable {
    /// The dot.
    public let look: VerdictLook
    /// The words beside it.
    public let words: AppWords
    /// Why, for a reader who wants more.
    public let reason: ResultReason?
}

/// The check every run gets when it has none of its own: it looks only at
/// whether each change happened.
let builtInCheck = "claims"

/// Before a repository's name, in the name of the check that ran its tests.
private let testsCheck = "tests:"

/// How a run came out, or nil when there is nothing the owner needs to be
/// told: a plain answer, a run whose changes all happened, and a run still
/// at work.
func runResult(_ run: Run) -> RunResult? {
    guard run.state == .ended else { return nil }
    let verdict = run.verdict
    if let verdict, verdict.outcome == .fail { return failedResult(verdict) }
    switch run.reason {
    case .done?:
        if let verdict, verdict.outcome == .unknown { return unknownResult(verdict) }
        if run.differs { return differsResult(changes: run.changes) }
        return verdict.flatMap(passedResult)
    case .cancelled?: return RunResult(look: .unknown, words: "Stopped", reason: nil)
    case .limit?: return RunResult(look: .unknown, words: "Stopped at a limit", reason: nil)
    case .failed?: return RunResult(look: .fail, words: "Did not finish", reason: nil)
    // An end this app does not know is never passed over as a good one.
    default: return RunResult(look: .unknown, words: "Not known how it ended", reason: nil)
    }
}

/// A pass is said only for a check of the run's own. The built-in check's
/// pass is not: what it saw is the count of changes, which the run's line
/// says itself.
private func passedResult(_ verdict: Verdict) -> RunResult? {
    if verdict.check == builtInCheck { return nil }
    if verdict.strength == .verifies {
        return RunResult(look: .pass, words: "Verified", reason: firstEvidence(verdict))
    }
    if verdict.check.hasPrefix(testsCheck) {
        return RunResult(look: .pass, words: "Tests passed", reason: firstEvidence(verdict))
    }
    return RunResult(
        look: .light, words: ResultWords.passedItsCheck, reason: .words(ResultWords.plainMistakes))
}

private func failedResult(_ verdict: Verdict) -> RunResult {
    let words: AppWords =
        switch verdict.check {
        case builtInCheck: "A change failed"
        case let check where check.hasPrefix(testsCheck): "Tests failed"
        default: "Failed its check"
        }
    return RunResult(look: .fail, words: words, reason: firstEvidence(verdict))
}

private func unknownResult(_ verdict: Verdict) -> RunResult {
    let words: AppWords =
        switch verdict.check {
        case builtInCheck: "A change may not have happened"
        case let check where check.hasPrefix(testsCheck): "Tests did not finish"
        default: "Its check could not tell"
        }
    return RunResult(look: .doubt, words: words, reason: firstEvidence(verdict))
}

/// The reply's own account of what it did is not what the record holds.
private func differsResult(changes: Int) -> RunResult {
    guard changes == 0 else {
        return RunResult(look: .doubt, words: "The reply and the record differ", reason: nil)
    }
    return RunResult(
        look: .doubt, words: "Nothing was changed", reason: .words(ResultWords.saysItChanged))
}

private func firstEvidence(_ verdict: Verdict) -> ResultReason? {
    verdict.evidence.first.map { .evidence($0.text) }
}

/// The words for how a run came out that more than one place says.
enum ResultWords {
    /// A pass from a job's own check, before that check has caught every
    /// planted mistake.
    static let passedItsCheck: AppWords = "Passed its check"
    /// What such a pass is worth.
    static let plainMistakes: AppWords =
        "This check rules out plain mistakes. It does not show the work is right."
    /// Why "Nothing was changed" is said.
    static let saysItChanged: AppWords =
        "The reply says it changed something, but Lamplighter's record of this run holds no change."
}
