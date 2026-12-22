// What a connector's page does when the owner presses: switch one tool on
// or off, approve the tools exactly as the review showed them, check the
// sign-in, sign out, and sign in in a window. Each act goes through the act
// runner of the source that drew the page. A change moves the mark of the
// connectors, which reads the page again by itself; the page reads again
// only when the table of answers says so.

import LinkRecords
import Observation

/// One connector's presses.
@MainActor @Observable public final class ConnectorActs {
    /// The connector's server.
    public let server: String
    /// "Approve these tools".
    public let approve: ActControl<ConnectorApproveParams, ConnectorApproveReturns>?
    /// "Check that it works".
    public let check: ActControl<ConnectorCheckParams, ConnectorCheckReturns>?
    /// "Sign out".
    public let signOut: ActControl<ConnectorSignOutParams, ConnectorSignOutReturns>?
    /// The sign-in in a window, then `connector.check`.
    public let signIn: SignInStep<ConnectorCheckParams, ConnectorCheckReturns>
    /// The switch of each tool, made at its first press.
    public private(set) var switches:
        [String: ActControl<ConnectorSetToolParams, ConnectorSetToolReturns>] = [:]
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
        approve = acts?.control(for: Calls.connectorApprove)
        check = acts?.control(for: Calls.connectorCheck)
        signOut = acts?.control(for: Calls.connectorSignOut)
        signIn = SignInStep(
            steps: steps, source: source, acts: acts, tell: Calls.connectorCheck)
    }

    /// The read the page names.
    public var params: ConnectorGetParams { ConnectorGetParams(server: server) }

    /// The read, as the builder takes it.
    public var read: ReadState<ConnectorGetReturns> {
        loader.state(Calls.connectorGet, params)
    }

    /// The owner flipped a tool's switch. Switching one on adds standing
    /// power, so the service asks for the stronger confirmation.
    public func setTool(_ tool: String, on: Bool) async {
        guard let control = toolSwitch(tool) else { return }
        await control.press(ConnectorSetToolParams(server: server, tool: tool, on: on))
        await readAgain(after: control.state)
    }

    /// The switch of one tool, or nil on a source with no act runner.
    public func toolSwitch(_ tool: String) -> ActControl<
        ConnectorSetToolParams, ConnectorSetToolReturns
    >? {
        if let made = switches[tool] { return made }
        guard let acts else { return nil }
        let control = acts.control(for: Calls.connectorSetTool)
        switches[tool] = control
        return control
    }

    /// The owner pressed "Approve these tools": the tools go back as the
    /// review showed them, so a change since is refused, not approved.
    public func approveTools(_ page: ConnectorReviewPage) async {
        guard let approve else { return }
        await approve.press(ConnectorApproveParams(server: server, toolsHash: page.shown))
        await readAgain(after: approve.state)
    }

    /// The owner pressed "Check that it works".
    public func checkIt() async {
        guard let check else { return }
        await check.press(ConnectorCheckParams(server: server))
        await readAgain(after: check.state)
    }

    /// The owner pressed "Sign out".
    public func signOutNow() async {
        guard let signOut else { return }
        await signOut.press(ConnectorSignOutParams(server: server))
        await readAgain(after: signOut.state)
    }

    /// The owner pressed "Sign in" or "Sign in again". The connector's name
    /// reaches the command only when `connector.list` gave it.
    public func signInNow(listed: [String]) async {
        await signIn.signIn(
            .connectorSignIn, .name(server, from: listed),
            tell: ConnectorCheckParams(server: server))
        if let told = signIn.telling?.act.state {
            await readAgain(after: told)
        }
    }

    /// The owner confirmed the card of an act the service challenged, such
    /// as an approval or a tool switched on, which ask for the strong yes:
    /// the act goes again with the confirmation, and the page reads again
    /// when the table of answers says so.
    public func confirm<Params, Returns>(_ control: ActControl<Params, Returns>) async {
        await control.pressConfirming()
        await readAgain(after: control.state)
    }

    /// The page closed: each act's answer is let go.
    public func closed() {
        approve?.leave()
        check?.leave()
        signOut?.leave()
        signIn.telling?.act.leave()
        for control in switches.values { control.leave() }
    }

    /// The connector is read again when the table of answers says so.
    private func readAgain(after state: ActState) async {
        guard state.screenReadsAgain else { return }
        await loader.tryAgain(Calls.connectorGet, params)
    }
}
