// A sign-in the owner makes in a window the command opens: a connector's or
// a web site's. The step runs long, up to its time limit, while the page
// says the window is open and offers "Stop waiting". When it ends well the
// service is told by name, so it reads the new sign-in from the Keychain:
// `connector.check` after a connector's, `site.took_sign_in` after a
// site's. With the link down then, nothing is queued, and the page says
// "Lamplighter has not been told yet" with a control to tell it.

import LinkRecords
import Observation

/// Where a sign-in stands.
public enum SignInStage: Sendable, Equatable {
    /// Not started.
    case idle
    /// The window is open and the step waits for the owner there.
    case waiting
    /// The step ended, as this says.
    case ended(StepOutcome)
}

/// One page's sign-in, and the telling after it.
@MainActor @Observable
public final class SignInStep<
    Params: Codable & Sendable, Returns: Codable & Sendable
> {
    /// Where it stands.
    public private(set) var stage: SignInStage = .idle
    /// The telling after it, or nil on a source with no act runner.
    public let telling: TellAfterStep<Params, Returns>?
    @ObservationIgnored private let steps: StepRunner?
    @ObservationIgnored private let source: StepSource
    @ObservationIgnored private var running: LongStep?
    /// A press is being started: the stage says so only once it runs, when
    /// there is something for "Stop waiting" to stop.
    @ObservationIgnored private var starting = false

    /// The sign-in of a page drawn from this source, whose steps act on
    /// that source's install. With no step runner nothing runs.
    public init(
        steps: StepRunner?, source: StepSource, acts: ActRunner?, tell call: Call<Params, Returns>
    ) {
        self.steps = steps
        self.source = source
        telling = acts.map { TellAfterStep(runner: $0, call: call) }
    }

    /// The owner pressed the sign-in's control. The step runs until it
    /// ends, then the service is told when it ended well. A second press
    /// while the window is open starts nothing.
    ///
    /// `typed` holds what the owner typed for the sign-in, such as a key made
    /// at the service, and is cleared whether the step ran or not.
    public func signIn(
        _ step: Step, _ arguments: [StepArgument], typed: SecretHolder? = nil,
        tell params: Params
    ) async {
        defer { typed?.clear() }
        guard stage != .waiting, !starting, let steps else { return }
        starting = true
        let start = await steps.start(step, arguments, secret: typed, from: source)
        starting = false
        switch start {
        case .notRun(let refusal):
            stage = .ended(.notRun(refusal))
        case .running(let started):
            running = started
            stage = .waiting
            let outcome = await started.untilEnded()
            running = nil
            stage = .ended(outcome)
            await telling?.stepEnded(outcome, tell: params)
        }
    }

    /// The owner pressed "Stop waiting": the window's command is ended, and
    /// the sign-in ends as stopped.
    public func stopWaiting() async {
        await running?.stop()
    }
}
