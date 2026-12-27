// A sign-in to an account as a page follows it: asked for, on its way in the
// browser or with a token, read by the service, or ended with why. A new
// account's page and an account's own page both hold one.

import LinkRecords
import Observation

/// Where signing in to an account stands, for the page that does it.
public enum SignInStanding: Sendable, Equatable {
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

/// One page's sign-in to an account.
@MainActor @Observable public final class AccountSignIn {
    /// The sign-in's command, then `connector.check`.
    public let step: SignInStep<ConnectorCheckParams, ConnectorCheckReturns>
    /// The owner pressed a sign-in where no step can run, as in the trial
    /// copy.
    private var pressedWithNoSteps = false
    /// The page that shows a sign-in's end is past it.
    private var isPastTheLast = false
    @ObservationIgnored private let hasSteps: Bool

    /// The sign-in of a page, through the act runner and the steps of the
    /// source that drew it. The reader has neither.
    init(acts: ActRunner?, steps: StepRunner?, source: StepSource) {
        hasSteps = steps != nil
        step = SignInStep(steps: steps, source: source, acts: acts, tell: Calls.connectorCheck)
    }

    /// Where it stands.
    public var standing: SignInStanding {
        if isPastTheLast { return .asking }
        if pressedWithNoSteps { return .failed(.words(AccountWords.notInTrial)) }
        switch step.stage {
        case .idle: return .asking
        case .waiting: return .waiting
        case .ended(.done): return standingOnceSignedIn
        // The owner stopped it, and knows.
        case .ended(.failed(let failure)) where failure.ending == .stopped: return .asking
        case .ended(let outcome): return outcome.saying.map { .failed($0) } ?? .asking
        }
    }

    /// Whether the last sign-in ended well and the service took it.
    public var wasTaken: Bool {
        guard let found = step.telling?.act.result else { return false }
        return found.connector.state != .signInNeeded
    }

    /// A page that signs in has opened. How an earlier sign-in ended was
    /// shown on the page before it, and would stand on this one for good.
    public func pageAsks() {
        guard standing != .waiting else { return }
        isPastTheLast = true
    }

    /// The step ended well, so what is left is what the service found.
    private var standingOnceSignedIn: SignInStanding {
        guard let telling = step.telling else { return .asking }
        if telling.notToldYet { return .notTold }
        guard let found = telling.act.result else {
            return telling.act.state.isAtAnEnd ? .asking : .reading
        }
        // The page moves on by itself once the list is read again.
        return found.connector.state == .signInNeeded ? .notWorking(found.line) : .reading
    }

    /// Whether a press can start a sign-in here. Where it can't, the page says
    /// so, and what was typed is let go.
    func mayStart(letGoOf typed: SecretHolder?) -> Bool {
        isPastTheLast = false
        pressedWithNoSteps = !hasSteps
        if !hasSteps { typed?.clear() }
        return hasSteps
    }

    /// Signs in to the account with this id, one of `listed`, perhaps with
    /// the key of another account of the same person.
    func run(_ server: String, keyOf: String?, typed: SecretHolder?, listed: [String]) async {
        let whoseKey = keyOf.map { [StepArgument.name($0, from: listed)] } ?? []
        await step.signIn(
            .connectorSignIn, [.name(server, from: listed)] + whoseKey, typed: typed,
            tell: ConnectorCheckParams(server: server))
    }
}
