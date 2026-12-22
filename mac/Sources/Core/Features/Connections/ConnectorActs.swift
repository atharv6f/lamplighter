// What an account's page does when the owner presses: sign in, allow what is
// switched on, switch something on or off, try the sign-in, and disconnect.
// Each act goes through the act runner of the source that drew the page. A
// change moves the mark of the connectors, which reads the page again by
// itself; the page reads again only when the table of answers says so.

import LinkRecords
import Observation

/// Where connecting an account stands, for the page that signs in to it.
public enum ConnectStanding: Sendable, Equatable {
    /// The page asks for what the sign-in needs.
    case asking
    /// The sign-in runs: in the browser, or trying a token.
    case waiting
    /// It ended well, and the service reads the account's tools.
    case reading
    /// It ended without a sign-in, for this reason.
    case failed(StepSaying)
    /// It ended well, and the account still cannot be used. The words are
    /// the service's.
    case notWorking(MarkedText)
    /// It ended well, and the service could not be told.
    case notTold
}

/// One account's presses.
@MainActor @Observable public final class ConnectorActs {
    /// The connector's server.
    public let server: String
    /// The offered account's connector is made here, at the first sign-in.
    public let add: ActControl<ConnectorAddParams, ConnectorAddReturns>?
    /// "Allow", and switching something on.
    public let approve: ActControl<ConnectorApproveParams, ConnectorApproveReturns>?
    /// "Check".
    public let check: ActControl<ConnectorCheckParams, ConnectorCheckReturns>?
    /// "Disconnect".
    public let remove: ActControl<ConnectorRemoveParams, ConnectorRemoveReturns>?
    /// The sign-in in a window, then `connector.check`.
    public let signIn: SignInStep<ConnectorCheckParams, ConnectorCheckReturns>
    /// The switch-off of each tool, made at its first press.
    public private(set) var switches:
        [String: ActControl<ConnectorSetToolParams, ConnectorSetToolReturns>] = [:]
    /// The owner pressed a sign-in where no step can run, as in the trial
    /// copy.
    private var pressedWithNoSteps = false
    /// The page that shows a sign-in's end is past it.
    private var isPastLastSignIn = false
    @ObservationIgnored private let hasSteps: Bool
    @ObservationIgnored private let loader: ReadLoader
    @ObservationIgnored private let acts: ActRunner?

    /// The presses on one connector, through the act runner and the steps
    /// of the source that drew the page. The reader has neither.
    public init(
        server: String, loader: ReadLoader, acts: ActRunner?, steps: StepRunner?,
        source: StepSource
    ) {
        self.server = server
        self.loader = loader
        self.acts = acts
        hasSteps = steps != nil
        add = acts?.control(for: Calls.connectorAdd)
        approve = acts?.control(for: Calls.connectorApprove)
        check = acts?.control(for: Calls.connectorCheck)
        remove = acts?.control(for: Calls.connectorRemove)
        signIn = SignInStep(
            steps: steps, source: source, acts: acts, tell: Calls.connectorCheck)
    }

    /// The read the page names.
    public var params: ConnectorGetParams { ConnectorGetParams(server: server) }

    /// The read, as the builder takes it.
    public var read: ReadState<ConnectorGetReturns> {
        loader.state(Calls.connectorGet, params)
    }

    /// Where connecting the account stands.
    public var standing: ConnectStanding {
        if isPastLastSignIn { return .asking }
        if pressedWithNoSteps { return .failed(.words(AccountWords.notInTrial)) }
        switch signIn.stage {
        case .idle: return .asking
        case .waiting: return .waiting
        case .ended(.done): return standingOnceSignedIn
        // The owner stopped it, and knows.
        case .ended(.failed(let failure)) where failure.ending == .stopped: return .asking
        case .ended(let outcome): return outcome.saying.map { .failed($0) } ?? .asking
        }
    }

    /// Whether the last sign-in ended well and the service took it.
    public var tookSignIn: Bool {
        guard let found = signIn.telling?.act.result else { return false }
        return found.connector.state != .signInNeeded
    }

    /// A page that signs in has opened. How an earlier sign-in ended was
    /// shown on the page before it, and would stand on this one for good.
    public func pageAsks() {
        guard standing != .waiting else { return }
        isPastLastSignIn = true
    }

    /// The step ended well, so what is left is what the service found.
    private var standingOnceSignedIn: ConnectStanding {
        guard let telling = signIn.telling else { return .asking }
        if telling.notToldYet { return .notTold }
        guard let found = telling.act.result else {
            return telling.act.state.isAtAnEnd ? .asking : .reading
        }
        // The page moves on by itself once the list is read again.
        return found.connector.state == .signInNeeded ? .notWorking(found.line) : .reading
    }

    /// The owner pressed the sign-in's button. An account on offer gets its
    /// connector first, so that nothing is left behind by looking at the
    /// page. The name reaches the command only when `connector.list` gave it.
    public func connect(_ page: SignInPage, typed: SecretHolder?, listed: [String]) async {
        guard hasSteps else {
            pressedWithNoSteps = true
            isPastLastSignIn = false
            typed?.clear()
            return
        }
        if !page.added {
            guard await added() else {
                typed?.clear()
                return
            }
        }
        await runSignIn(typed: typed, listed: listed)
    }

    private func runSignIn(typed: SecretHolder?, listed: [String]) async {
        isPastLastSignIn = false
        await signIn.signIn(
            .connectorSignIn, .name(server, from: listed), typed: typed,
            tell: ConnectorCheckParams(server: server))
        if let told = signIn.telling?.act.state {
            await readAgain(after: told)
        }
    }

    private func added() async -> Bool {
        guard let add else { return false }
        await add.press(ConnectorAddParams(server: server))
        return add.state == .done
    }

    /// The owner pressed "Sign in again" on a connected account whose key or
    /// app is kept, so nothing is typed.
    public func signInAgain(listed: [String]) async {
        guard hasSteps else {
            pressedWithNoSteps = true
            isPastLastSignIn = false
            return
        }
        await runSignIn(typed: nil, listed: listed)
    }

    /// The owner allowed the tools as the page showed them, but for the ones
    /// switched off there. The hash of what was shown goes back with them, so
    /// a change since is refused, not approved.
    public func allow(shown: Hash, off: Set<String>) async {
        guard let approve else { return }
        await approve.press(
            ConnectorApproveParams(server: server, toolsHash: shown, off: off.sorted()))
        await readAgain(after: approve.state)
    }

    /// The owner flipped the switch of a row on a connected account. Off
    /// takes effect at once, tool by tool. On is one approval for all the
    /// row's tools, so the owner confirms once.
    public func setLine(_ line: ToolLine, on: Bool, page: ConnectedPage) async {
        guard on else {
            for tool in line.names {
                guard await switchOff(tool) else { return }
            }
            return
        }
        let off = page.tools.lines.filter { !$0.on && $0.id != line.id }.flatMap(\.names)
        await allow(shown: page.shown, off: Set(off))
    }

    private func switchOff(_ tool: String) async -> Bool {
        guard let control = toolSwitch(tool) else { return false }
        await control.press(ConnectorSetToolParams(server: server, tool: tool, on: false))
        await readAgain(after: control.state)
        return control.state == .done
    }

    /// The switch-off of one tool, or nil on a source with no act runner.
    private func toolSwitch(_ tool: String) -> ActControl<
        ConnectorSetToolParams, ConnectorSetToolReturns
    >? {
        if let made = switches[tool] { return made }
        guard let acts else { return nil }
        let control = acts.control(for: Calls.connectorSetTool)
        switches[tool] = control
        return control
    }

    /// The owner pressed "Check", or "Try again" on an account that did not
    /// answer.
    public func checkIt() async {
        guard let check else { return }
        await check.press(ConnectorCheckParams(server: server))
        await readAgain(after: check.state)
    }

    /// The owner confirmed "Disconnect". Says whether it is done, so the
    /// page can close.
    public func disconnect() async -> Bool {
        guard let remove else { return false }
        await remove.press(ConnectorRemoveParams(server: server))
        await readAgain(after: remove.state)
        return remove.state == .done
    }

    /// The owner confirmed the card of an act the service challenged, such
    /// as an approval, which asks for the strong yes: the act goes again
    /// with the confirmation, and the page reads again when the table of
    /// answers says so.
    public func confirm<Params, Returns>(_ control: ActControl<Params, Returns>) async {
        await control.pressConfirming()
        await readAgain(after: control.state)
    }

    /// The page closed: each act's answer is let go.
    public func closed() {
        add?.leave()
        approve?.leave()
        check?.leave()
        remove?.leave()
        signIn.telling?.act.leave()
        for control in switches.values { control.leave() }
    }

    /// The connector is read again when the table of answers says so.
    private func readAgain(after state: ActState) async {
        guard state.screenReadsAgain else { return }
        await loader.tryAgain(Calls.connectorGet, params)
    }
}
