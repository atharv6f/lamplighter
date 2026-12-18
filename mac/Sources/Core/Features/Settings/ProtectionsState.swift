// "How you are protected" and "What this does not stop", as values. Both
// are read from `protection.list`: the walls, the nets with the rate each
// caught in the service's own test, the threat model's own list of what
// they do not stop, and whether the stronger confirmation is a signature.

import LinkRecords
import Words

/// "How you are protected".
public struct ProtectionsState: Sendable, Equatable {
    /// The walls and nets, as the read has them.
    public let shown: ProtectionsShown
    /// "Run a drill" and the drill this page started.
    public let drill: ProtectionsDrill
    /// Whether "Its limits" is drawn: "What this does not stop" opens.
    public let limits: Bool
    /// Whether the row "Signed confirmation" opens its set-up.
    public let signedSetUp: Bool
}

/// The walls and nets, as the read has them.
public enum ProtectionsShown: Sendable, Equatable {
    /// They are on their way.
    case loading
    /// They could not be read.
    case couldNotRead
    /// The walls, the nets, and whether the stronger confirmation is signed.
    case listed(ProtectionsListed)
}

/// The page once read.
public struct ProtectionsListed: Sendable, Equatable {
    /// What always holds, in the service's words.
    public let walls: [MarkedText]
    /// What catches most cases, each with its rate.
    public let nets: [ProtectionsNet]
    /// What "Only you can use Lamplighter" says. Only while the stronger
    /// confirmation is a signature does it add that actions that cannot be
    /// undone also need Touch ID, which another program cannot give.
    public let onlyYou: [AppWords]
    /// Whether the stronger confirmation is a signature: the row "Signed
    /// confirmation" says on or off.
    public let signed: Bool
}

/// One net and its rate.
public struct ProtectionsNet: Sendable, Equatable {
    /// What it does, in the service's words.
    public let line: MarkedText
    /// What it caught in the service's own test, or that it is not
    /// measured here yet.
    public let rate: ProtectionsRate
}

/// A net's rate.
public enum ProtectionsRate: Sendable, Equatable {
    /// "Not measured here yet".
    case notMeasured
    /// The share it caught, such as "92.5%", and on which day.
    case caught(AppWords, on: ShownValue?)
}

/// "Run a drill", and the drill it started.
public struct ProtectionsDrill: Sendable, Equatable {
    /// Whether it may be pressed now.
    public let start: MaySend
    /// Where the press is.
    public let act: ActState
    /// The drill, while this page started one.
    public let work: SettingsWork<DrillResult>?

    /// Whether the drill this page started still runs: a second drill waits
    /// until it ends.
    public var running: Bool {
        if case .running = work { true } else { false }
    }
}

/// What "How you are protected" is built from beyond its presses.
public struct ProtectionsInputs: Sendable {
    /// The main source's state.
    public let state: WatcherState
    /// The walls and nets.
    public let protections: ReadState<ProtectionListReturns>
    /// What the last hello of the source said it offers.
    public let facts: LinkFacts?
    /// The operations the store holds.
    public let operations: [OperationId: LinkOperation]
    /// Whether the gate opens "What this does not stop".
    public let limitsOpens: Bool
    /// Whether the gate opens the signed confirmation's set-up.
    public let signedSetUpOpens: Bool

    /// Gathers the inputs.
    public init(
        state: WatcherState, protections: ReadState<ProtectionListReturns>, facts: LinkFacts?,
        operations: [OperationId: LinkOperation], limitsOpens: Bool, signedSetUpOpens: Bool
    ) {
        self.state = state
        self.protections = protections
        self.facts = facts
        self.operations = operations
        self.limitsOpens = limitsOpens
        self.signedSetUpOpens = signedSetUpOpens
    }
}

/// "How you are protected" from its inputs and its press.
@MainActor public func protectionsState(
    _ inputs: ProtectionsInputs, presses: ProtectionsPresses
) -> ProtectionsState {
    let shown: ProtectionsShown
    switch inputs.protections {
    case .notAsked, .loading: shown = .loading
    case .failed: shown = .couldNotRead
    case .loaded(let answer):
        shown = .listed(
            ProtectionsListed(
                walls: answer.protections.filter(\.wall).map(\.line),
                nets: answer.protections.filter { !$0.wall }.map(net),
                onlyYou: [ProtectionsWords.onlyYouDetail]
                    + (answer.signedConfirmation ? [ProtectionsWords.touchID] : []),
                signed: answer.signedConfirmation))
    }
    let started = presses.drill?.result?.operation.id
    return ProtectionsState(
        shown: shown,
        drill: ProtectionsDrill(
            start: inputs.state.maySend(Calls.protectionDrill.row, offered: inputs.facts),
            act: presses.drill?.state ?? .ready,
            work: started.flatMap { inputs.operations[$0] }.map(SettingsWork.init)),
        limits: inputs.limitsOpens,
        signedSetUp: inputs.signedSetUpOpens)
}

private func net(_ protection: Protection) -> ProtectionsNet {
    guard let ppm = protection.measuredPpm else {
        return ProtectionsNet(line: protection.line, rate: .notMeasured)
    }
    return ProtectionsNet(
        line: protection.line,
        rate: .caught(percentWords(ppm), on: protection.measuredOn.map(dayWords)))
}

/// Parts per million as a share with one decimal where it has one:
/// 925,000 is "92.5%", 1,000,000 is "100%".
func percentWords(_ ppm: Int) -> AppWords {
    let tenths = (ppm + 500) / 1_000
    guard tenths % 10 != 0 else { return "\(tenths / 10)%" }
    return "\(tenths / 10).\(tenths % 10)%"
}

/// "What this does not stop".
public enum LimitsState: Sendable, Equatable {
    /// The list is on its way.
    case loading
    /// It could not be read.
    case couldNotRead
    /// The threat model's own list, entry by entry, in its words.
    case listed([MarkedText])
}

/// "What this does not stop" from the read it shares with "How you are
/// protected".
public func limitsState(_ protections: ReadState<ProtectionListReturns>) -> LimitsState {
    switch protections {
    case .notAsked, .loading: .loading
    case .failed: .couldNotRead
    case .loaded(let answer): .listed(answer.notStopped)
    }
}
