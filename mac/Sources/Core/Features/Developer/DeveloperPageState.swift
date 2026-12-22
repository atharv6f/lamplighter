// The Developer page: the tools that look into a run, the evidence, and the
// parts. Most rows open a page of their own; three need something from the
// service or the Mac first: "Open Phoenix" needs the trace port, the two
// pages about one run need a run to open on, and the trial copy's row
// follows the trial copy as it opens.

import Foundation
import LinkRecords
import Ports
import Words

/// What the Developer page draws beyond its fixed rows.
public struct DeveloperPageState: Sendable, Equatable {
    /// The trace viewer's own page on this Mac, for "Open Phoenix". Nil while
    /// the settings give no trace port, so there is no control.
    public let phoenix: TraceLinkState?
    /// The newest run of today, which "What the model was sent" and "Run
    /// again from a step" open on, or why those rows open nothing.
    public let newestRun: DeveloperNewestRun
    /// The trial copy's row.
    public let trial: DeveloperTrialRow
}

/// Today's newest run, as the rows about one run need it.
public enum DeveloperNewestRun: Sendable, Equatable {
    /// Today's runs are being read: the rows wait, and say nothing false.
    case looking
    /// Today has no run yet.
    case none
    /// Today's runs could not be read.
    case notRead
    /// The run the rows open on.
    case run(RunId)

    /// The run, when there is one.
    public var run: RunId? {
        if case .run(let id) = self { return id }
        return nil
    }
}

/// The trial copy's row, as the trial copy's state makes it.
public enum DeveloperTrialRow: Sendable, Equatable {
    /// A press starts the trial copy and opens it.
    case opens
    /// The trial copy is being started and linked: a press does nothing.
    case opening
    /// The last press could not open it, with why. A press tries again.
    case couldNotOpen(DeveloperTrialProblem)
    /// This shell cannot open a trial copy: it is a trial copy itself, or a
    /// picture of a page.
    case notFromHere

    /// Whether a press on the row starts the trial copy. It does only while
    /// the trial copy is not being opened, so two presses never run
    /// `trial_start` twice.
    public var startsOnPress: Bool {
        switch self {
        case .opens, .couldNotOpen: true
        case .opening, .notFromHere: false
        }
    }
}

/// Why the trial copy could not be opened, as the row says it.
public enum DeveloperTrialProblem: Sendable, Equatable {
    /// `trial_start` did not start it, with why: the command's own message,
    /// or the app's words when it gave none or could not run.
    case didNotStart(StepSaying)
    /// The trial copy's socket is in a folder another account could change.
    case unsafeFolder
    /// The trial copy started and did not answer as a trial copy.
    case didNotLink
}

/// The Developer page, from today's report, the settings of the source shown
/// and the trial copy's state. `trial` is nil in a shell that cannot open a
/// trial copy.
public func developerPageState(
    day: ReadState<RecordDayReturns>, settings: ReadState<SettingsGetReturns>,
    trial: TrialState?
) -> DeveloperPageState {
    DeveloperPageState(
        phoenix: phoenixAddress(settings), newestRun: newestRun(day),
        trial: trial.map(developerTrialRow) ?? .notFromHere)
}

/// The viewer's own page, at the trace port the settings give. It passes the
/// same check as any trace address, so it can only be on this Mac.
private func phoenixAddress(_ settings: ReadState<SettingsGetReturns>) -> TraceLinkState? {
    guard case .loaded(let answer) = settings, let port = answer.settings.tracePort else {
        return nil
    }
    return TraceLinkState(address: "http://127.0.0.1:\(port)/", tracePort: port)
}

/// The run of the report that began last.
private func newestRun(_ day: ReadState<RecordDayReturns>) -> DeveloperNewestRun {
    switch day {
    case .notAsked, .loading: return .looking
    case .failed: return .notRead
    case .loaded(let answer):
        guard let newest = answer.runs.max(by: { $0.startedAt < $1.startedAt }) else {
            return .none
        }
        return .run(newest.id)
    }
}

/// The row for the trial copy's state. Once it is linked the shell is drawn
/// from it, so this page is not on screen; the row then reads as opening.
func developerTrialRow(_ state: TrialState) -> DeveloperTrialRow {
    switch state {
    case .off: .opens
    case .opening, .linked: .opening
    case .couldNotOpen(let problem): .couldNotOpen(developerTrialProblem(problem))
    }
}

private func developerTrialProblem(_ problem: TrialProblem) -> DeveloperTrialProblem {
    switch problem {
    case .step(.failed(let failure)): .didNotStart(failure.saying)
    case .step(.notRun(let refusal)): .didNotStart(.words(refusal.words))
    case .step(.done), .noSocket, .notLinked: .didNotLink
    case .socketFolder: .unsafeFolder
    }
}
