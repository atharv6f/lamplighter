// What a run of the product's own tests showed, as the kill tests' page and
// the parts' page draw it: how many passed, the first that failed with the
// promise it checks, and how long it took.

import LinkRecords
import Words

/// A run of the product's own tests.
public struct DeveloperTestRun: Sendable, Equatable {
    /// "41 of 43 passed".
    public let passed: AppWords
    /// Whether every test that ran passed.
    public let allPassed: Bool
    /// The first test that failed, and the promise it checks, as the service
    /// words it.
    public let firstFailure: MarkedText?
    /// How long it took: "3 min 12 s".
    public let took: AppWords
}

/// The run, from the operation's result.
public func developerTestRun(_ run: TestRun) -> DeveloperTestRun {
    DeveloperTestRun(
        passed: "\(countWords(run.passed)) of \(countWords(run.ran)) passed",
        allPassed: run.passed == run.ran, firstFailure: run.firstFailure,
        took: developerDuration(run.seconds))
}
