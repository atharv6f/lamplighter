// What an account's page does when the owner presses: allow what they
// answered, change an answer, its name or when it is used, sign in again, try
// the sign-in, and disconnect. Each act goes through the act runner of the
// source that drew the page. A change moves the mark of the connectors, which
// reads the page again by itself; the page reads again only when the table of
// answers says so.

import Foundation
import LinkRecords
import Observation

/// One account's presses.
@MainActor @Observable public final class ConnectorActs {
    /// The account's id.
    public let server: String
    /// The job whose ask for the app the approval answers, or nil on the
    /// account's own page.
    private let job: JobId?
    /// "Allow": the tools as shown, with the owner's answers and the name.
    public let approve: ActControl<ConnectorApproveParams, ConnectorApproveReturns>?
    /// An answer of an account in use.
    public let setAnswers: ActControl<ConnectorSetAnswersParams, ConnectorSetAnswersReturns>?
    /// Its name, when it is used, and whether it is the main one.
    public let change: ActControl<ConnectorChangeParams, ConnectorChangeReturns>?
    /// "Check".
    public let check: ActControl<ConnectorCheckParams, ConnectorCheckReturns>?
    /// "Disconnect".
    public let remove: ActControl<ConnectorRemoveParams, ConnectorRemoveReturns>?
    /// A new sign-in to it.
    public let signIn: AccountSignIn
    @ObservationIgnored private let loader: ReadLoader

    /// The presses on one account, through the act runner and the steps of the
    /// source that drew the page. The reader has neither.
    public init(
        server: String, loader: ReadLoader, acts: ActRunner?, steps: StepRunner?,
        source: StepSource, job: JobId? = nil
    ) {
        self.server = server
        self.job = job
        self.loader = loader
        approve = acts?.control(for: Calls.connectorApprove)
        setAnswers = acts?.control(for: Calls.connectorSetAnswers)
        change = acts?.control(for: Calls.connectorChange)
        check = acts?.control(for: Calls.connectorCheck)
        remove = acts?.control(for: Calls.connectorRemove)
        signIn = AccountSignIn(acts: acts, steps: steps, source: source)
    }

    /// The read the page names.
    public var params: ConnectorGetParams { ConnectorGetParams(server: server) }

    /// The read, as the builder takes it.
    public var read: ReadState<ConnectorGetReturns> {
        loader.state(Calls.connectorGet, params)
    }

    /// The owner pressed the sign-in's button. Its id reaches the command only
    /// when `connector.list` gave it.
    public func connect(typed: SecretHolder?, listed: [String]) async {
        guard signIn.mayStart(letGoOf: typed) else { return }
        await signIn.run(server, keyOf: nil, typed: typed, listed: listed)
        if let told = signIn.step.telling?.act.state {
            await readAgain(after: told)
        }
    }

    /// The owner allowed the tools as the page showed them, each with their
    /// answer. The hash of what was shown goes back with them, so a change
    /// since is refused, not approved. A nil name leaves the account's as it is.
    public func allow(shown: Hash, answers: [ToolAnswer], name: String?) async {
        guard let approve else { return }
        await approve.press(
            ConnectorApproveParams(
                server: server, toolsHash: shown, answers: answers, name: name, job: job))
        await readAgain(after: approve.state)
    }

    /// The owner picked an answer for a row of an account in use. It is one
    /// act for all the row's tools, so the owner confirms once at most.
    public func answer(_ answer: AccountAnswer, for line: ToolLine) async {
        guard let setAnswers, answer != line.answer else { return }
        await setAnswers.press(
            ConnectorSetAnswersParams(server: server, answers: line.answered(answer)))
        await readAgain(after: setAnswers.state)
    }

    /// The owner gave it a new name. Says whether it is saved, so the field
    /// can close.
    public func rename(to typed: String, from name: String) async -> Bool {
        let new = typed.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !new.isEmpty, new != name else { return true }
        return await changes(ConnectorChangeParams(server: server, name: new))
    }

    /// The owner picked the picture of its mark. `letter` is none.
    public func mark(with symbol: AccountSymbol) async {
        _ = await changes(ConnectorChangeParams(server: server, symbol: symbol))
    }

    /// The owner picked the colour of its mark.
    public func mark(in colour: AccountColour) async {
        _ = await changes(ConnectorChangeParams(server: server, colour: colour))
    }

    /// The owner picked when it is used.
    public func use(_ use: AccountUse) async {
        _ = await changes(ConnectorChangeParams(server: server, use: use))
    }

    /// The owner made it its app's main account.
    public func makeMain() async {
        _ = await changes(ConnectorChangeParams(server: server, main: true))
    }

    private func changes(_ params: ConnectorChangeParams) async -> Bool {
        guard let change else { return false }
        await change.press(params)
        await readAgain(after: change.state)
        return change.state == .done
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
        // One that waits in the browser would come back to no account.
        await signIn.step.stopWaiting()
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
        approve?.leave()
        setAnswers?.leave()
        change?.leave()
        check?.leave()
        remove?.leave()
        signIn.step.telling?.act.leave()
    }

    /// The account is read again when the table of answers says so.
    private func readAgain(after state: ActState) async {
        guard state.screenReadsAgain else { return }
        await loader.tryAgain(Calls.connectorGet, params)
    }
}
