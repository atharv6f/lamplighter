// The developer settings page as one value: the app's one switch, which
// shows or hides Developer in the main side menu, the trace viewer with its
// port, and the two things the page opens outside the app.

import LinkRecords
import Ports
import Words

/// The developer settings page.
public struct SetDeveloperState: Sendable, Equatable {
    /// The app's switch "Show Developer in the side menu".
    public let showsDeveloper: Bool
    /// The trace viewer's row.
    public let viewer: SetDeveloperViewer
    /// The port's row.
    public let port: SetDeveloperPort
    /// What came of the last press that opened something, when it did not
    /// open.
    public let notOpened: AppWords?
    /// Whether "Open Phoenix" and "Show in Finder" are drawn: only the
    /// owner's own app opens anything outside it.
    public let opens: Bool
    /// Where the trial copy's row goes: the developer place, at its trial
    /// copy's row. Nil, and no row drawn, when the developer place does not
    /// open.
    public let trialCopy: Route?
    /// Where the row that measures another model goes. Nil when that page does
    /// not open.
    public let modelTest: Route?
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

/// The developer page from the main source's state, the settings as the
/// base read holds them, the source's facts, whether the developer place
/// and the page that measures another model open, the app's switches and the
/// page's presses.
@MainActor public func setDeveloperState(
    state: WatcherState, settings: ReadState<SettingsGetReturns>, facts: LinkFacts?,
    developerOpens: Bool, modelTestOpens: Bool, switches: AppSwitches, presses: SetDeveloperPresses
) -> SetDeveloperState {
    let saved: Int?
    if case .loaded(let answer) = settings {
        saved = answer.settings.tracePort
    } else {
        saved = nil
    }
    let mayType: MaySend
    if case .loaded = settings {
        mayType = state.maySend(Calls.settingsSet.row, offered: facts)
    } else {
        mayType = .leftOut
    }
    return SetDeveloperState(
        showsDeveloper: switches.value(of: .showDeveloper),
        viewer: viewer(settings),
        port: SetDeveloperPort(
            saved: saved, field: mayType, typedProblem: SetDeveloperPort.problem(presses.typedPort),
            act: presses.port?.state ?? .ready),
        notOpened: presses.lastOpening == .notOpened ? SetDeveloperWords.notOpened : nil,
        opens: presses.canOpen,
        trialCopy: developerOpens ? .developerTrial : nil,
        modelTest: modelTestOpens ? .settings(.modelTest) : nil)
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
