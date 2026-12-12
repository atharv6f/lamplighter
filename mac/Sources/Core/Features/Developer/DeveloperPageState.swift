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
    /// the settings give no trace port, so the control opens nothing.
    public let phoenix: TraceAddress?
    /// The newest run of today, which "What the model was sent" and "Run
    /// again from a step" open on. Nil while no run is known, so those rows
    /// say there is none yet.
    public let newestRun: RunId?
    /// The trial copy's row.
    public let trial: DeveloperTrialRow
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
    /// `trial_start` failed, with the command's own message when it gave one.
    case didNotStart(RecordText?)
    /// The app could not run `trial_start`.
    case couldNotRun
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

/// The UTC day the Developer page asks the report for: the contract counts
/// a report by the UTC day, whatever the owner's zone.
public func developerToday(_ now: Date) -> Day {
    ownerDay(now, in: DrawingZone(ownerZone: "UTC"))
}

/// The viewer's own page, at the trace port the settings give. It passes the
/// same check as any trace address, so it can only be on this Mac.
private func phoenixAddress(_ settings: ReadState<SettingsGetReturns>) -> TraceAddress? {
    guard case .loaded(let answer) = settings, let port = answer.settings.tracePort else {
        return nil
    }
    return checkedTraceAddress("http://127.0.0.1:\(port)/", tracePort: port)
}

/// The run of the report that began last.
private func newestRun(_ day: ReadState<RecordDayReturns>) -> RunId? {
    guard case .loaded(let answer) = day else { return nil }
    return answer.runs.max { $0.startedAt < $1.startedAt }?.id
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
    case .step(.failed(let failure)): .didNotStart(failure.message.map { RecordText($0) })
    case .step(.done), .noSocket: .didNotLink
    case .step(.notRun): .couldNotRun
    case .socketFolder: .unsafeFolder
    case .notLinked: .didNotLink
    }
}
