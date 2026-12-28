// What the page that adds an account does when the owner presses its
// sign-in: the service makes the account, then the owner signs in to it. It is
// made at the press and not before, so looking at the page leaves nothing
// behind. One made by a sign-in that failed is given again by the next.

import LinkRecords
import Observation

/// The presses of the page that adds an account.
@MainActor @Observable public final class AddAccountActs {
    /// Makes the account.
    public let add: ActControl<ConnectorAddParams, ConnectorAddReturns>?
    /// The sign-in to it.
    public let signIn: AccountSignIn
    /// The account that was made, by id.
    public private(set) var server: String?
    /// The owner pressed "Cancel" since the last sign-in was pressed.
    @ObservationIgnored private var gaveUp = false

    /// The presses, through the act runner and the steps of the source that
    /// drew the page. The reader has neither.
    public init(acts: ActRunner?, steps: StepRunner?, source: StepSource) {
        add = acts?.control(for: Calls.connectorAdd)
        signIn = AccountSignIn(acts: acts, steps: steps, source: source)
    }

    /// The owner pressed the sign-in of this way to add an account of the app.
    public func connect(
        _ app: AppHead, _ way: NewAccountWay, typed: SecretHolder?, listed: [String]
    ) async {
        gaveUp = false
        // The browser must not open once the owner has given up on it.
        guard signIn.mayStart(letGoOf: typed), let made = await makes(app), !gaveUp else {
            typed?.clear()
            return
        }
        server = made
        // The list may not hold the new account yet, and its id is the
        // service's own answer.
        await signIn.run(made, keyOf: way.keyOf, typed: typed, listed: listed + [made])
    }

    private func makes(_ app: AppHead) async -> String? {
        guard let add else { return nil }
        await add.press(ConnectorAddParams(service: app.service))
        return add.state == .done ? add.result?.server : nil
    }

    /// The owner pressed "Cancel": a sign-in that waits in the browser is given
    /// up, so one finished there later adds nothing.
    public func cancelled() async {
        gaveUp = true
        await signIn.step.stopWaiting()
    }

    /// The page closed: each act's answer is let go.
    public func closed() {
        add?.leave()
        signIn.step.telling?.act.leave()
    }
}
