// The developer settings page as one value: the trace viewer with its port,
// today's newest run, which two of the tools open on, the trial copy, the
// app's one switch, and what the page opens outside the app.

import LinkRecords
import Ports
import Words

/// The developer settings page.
public struct SetDeveloperState: Sendable, Equatable {
    /// The trace viewer's row.
    public let viewer: SetDeveloperViewer
    /// The newest run of today, which "What the model was sent" and "Run
    /// again from a step" open on, or why those rows open nothing.
    public let newestRun: DeveloperNewestRun
    /// The trial copy's row.
    public let trial: DeveloperTrialRow
    /// The app's switch "Show tokens and traces in chats".
    public let showsInChats: Bool
    /// The port's row.
    public let port: SetDeveloperPort
    /// What came of the last press that opened something, when it did not
    /// open.
    public let notOpened: AppWords?
    /// Whether the page can open the trace viewer and the settings file: only
    /// the owner's own app opens anything outside it.
    public let opens: Bool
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

    /// Why a row about one run opens nothing, when it is known.
    public var why: AppWords? {
        switch self {
        case .looking, .run: nil
        case .none: SetDeveloperWords.noRunYet
        case .notRead: SetDeveloperWords.runsNotRead
        }
    }
}

/// The trace viewer's row.
public enum SetDeveloperViewer: Sendable, Equatable {
    /// Traces are off: the settings hold no port.
    case off
    /// The viewer answers now, and "Open Phoenix" opens this address.
    case answering(TraceAddress)
    /// The viewer does not answer now. "Open Phoenix" still opens the
    /// address, where the browser says what it finds.
    case notAnswering(TraceAddress)
    /// The settings are on their way.
    case loading
    /// The settings could not be read.
    case couldNotRead
}

/// The port's row: the port as the settings hold it, and its field.
public struct SetDeveloperPort: Sendable, Equatable {
    /// The port the settings hold, or nil when traces are off or the
    /// settings are not read.
    public let saved: Int?
    /// Whether a new port may be sent now.
    public let field: MaySend
    /// Why the port typed cannot be sent, when it cannot.
    public let typedProblem: AppWords?
    /// Where the act of the last port sent is.
    public let act: ActState
}

/// What the developer page is built from beyond its presses.
public struct SetDeveloperInputs: Sendable {
    /// The main source's state.
    public let state: WatcherState
    /// The settings, as the base read holds them.
    public let settings: ReadState<SettingsGetReturns>
    /// Today's report, for its newest run.
    public let day: ReadState<RecordDayReturns>
    /// What the last hello of the source said it offers.
    public let facts: LinkFacts?
    /// The trial copy's state. Nil in a shell that cannot open one.
    public let trial: TrialState?

    /// Gathers the inputs.
    public init(
        state: WatcherState, settings: ReadState<SettingsGetReturns>,
        day: ReadState<RecordDayReturns>, facts: LinkFacts?, trial: TrialState?
    ) {
        self.state = state
        self.settings = settings
        self.day = day
        self.facts = facts
        self.trial = trial
    }
}

/// The developer page from its inputs, the app's switches and the page's
/// presses.
@MainActor public func setDeveloperState(
    _ inputs: SetDeveloperInputs, switches: AppSwitches, presses: SetDeveloperPresses
) -> SetDeveloperState {
    let read = inputs.settings.answer
    return SetDeveloperState(
        viewer: viewer(inputs.settings),
        newestRun: newestRun(inputs.day),
        trial: developerTrialRow(inputs.trial),
        showsInChats: switches.value(of: .showDeveloper),
        port: SetDeveloperPort(
            saved: read?.settings.tracePort,
            field: read == nil
                ? .leftOut : inputs.state.maySend(Calls.settingsSet.row, offered: inputs.facts),
            typedProblem: SetDeveloperPort.problem(presses.typedPort),
            act: presses.port?.state ?? .ready),
        notOpened: presses.lastOpening == .notOpened ? SetDeveloperWords.notOpened : nil,
        opens: presses.canOpen)
}

/// The run of the report that began last.
private func newestRun(_ day: ReadState<RecordDayReturns>) -> DeveloperNewestRun {
    switch day {
    case .notAsked, .loading: .looking
    case .failed: .notRead
    case .loaded(let answer):
        answer.runs.max { $0.startedAt < $1.startedAt }.map { .run($0.id) } ?? .none
    }
}

/// The viewer's row from the settings: off with no port, and otherwise its
/// address, which passes the same check as every trace link.
private func viewer(_ settings: ReadState<SettingsGetReturns>) -> SetDeveloperViewer {
    switch settings {
    case .notAsked, .loading: return .loading
    case .failed: return .couldNotRead
    case .loaded(let answer):
        guard let port = answer.settings.tracePort,
            let address = checkedTraceAddress("http://127.0.0.1:\(port)/", tracePort: port)
        else { return .off }
        return answer.settings.traceViewerUp ? .answering(address) : .notAnswering(address)
    }
}

extension SetDeveloperPort {
    /// Why a typed port cannot be sent: it must be a whole number from 1 to
    /// 65,535. Nothing typed yet is no problem.
    static func problem(_ typed: String) -> AppWords? {
        guard !typed.isEmpty else { return nil }
        return port(typed) == nil ? SetDeveloperWords.portRange : nil
    }

    /// The port typed, when it is a whole number from 1 to 65,535 in plain
    /// digits.
    static func port(_ typed: String) -> Int? {
        guard (1...5).contains(typed.count),
            typed.unicodeScalars.allSatisfy({ ("0"..."9") ~= $0 }),
            let port = Int(typed), (1...65_535).contains(port)
        else { return nil }
        return port
    }
}
