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

    /// Whether the run passed, so there is nothing for the owner to look at.
    var isGood: Bool { look == .pass || look == .light }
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
        if let tests = run.tests, tests.outcome != .pass { return testsResult(tests) }
        // A pass of the run's own check is about the work that was asked
        // for, so it is said before a pass of the repository's tests.
        return verdict.flatMap(passedResult) ?? run.tests.map(testsResult)
    case .cancelled?: return RunResult(look: .unknown, words: ChatWords.stopped, reason: nil)
    case .limit?: return RunResult(look: .unknown, words: "Limit reached", reason: nil)
    case .failed?: return RunResult(look: .fail, words: "Didn't finish", reason: nil)
    // An end this app does not know is never passed over as a good one.
    default: return RunResult(look: .unknown, words: "Unknown result", reason: nil)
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
        return RunResult(
            look: .pass, words: ResultWords.testsPassed, reason: firstEvidence(verdict))
    }
    return RunResult(
        look: .light, words: ResultWords.checkPassed, reason: .words(ResultWords.plainMistakes))
}

private func failedResult(_ verdict: Verdict) -> RunResult {
    let words: AppWords =
        switch verdict.check {
        case builtInCheck: "Change failed"
        case let check where check.hasPrefix(testsCheck): ResultWords.testsFailed
        default: "Check failed"
        }
    return RunResult(look: .fail, words: words, reason: firstEvidence(verdict))
}

private func unknownResult(_ verdict: Verdict) -> RunResult {
    let words: AppWords =
        switch verdict.check {
        case builtInCheck: "Change not confirmed"
        case let check where check.hasPrefix(testsCheck): ResultWords.testsUnfinished
        default: "Check inconclusive"
        }
    return RunResult(look: .doubt, words: words, reason: firstEvidence(verdict))
}

/// What the tests a coding chat's run ran itself said of the files as it
/// left them.
private func testsResult(_ tests: TestsResult) -> RunResult {
    let reason = tests.said.map { ResultReason.evidence($0) }
    switch tests.outcome {
    case .pass: return RunResult(look: .pass, words: ResultWords.testsPassed, reason: reason)
    case .fail: return RunResult(look: .fail, words: ResultWords.testsFailed, reason: reason)
    default: return RunResult(look: .doubt, words: ResultWords.testsUnfinished, reason: reason)
    }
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
    static let checkPassed: AppWords = "Check passed"
    /// The repository's own tests passed.
    static let testsPassed: AppWords = "Tests passed"
    /// They failed, or a change they do not allow kept them from running.
    static let testsFailed: AppWords = "Tests failed"
    /// They were cut short, so nothing says how they came out.
    static let testsUnfinished: AppWords = "Tests didn't finish"
    /// What a pass from such a job's check is worth.
    static let plainMistakes: AppWords = "Only catches plain mistakes"
    /// Why "Nothing was changed" is said.
    static let saysItChanged: AppWords = "The reply says something was changed"
}
