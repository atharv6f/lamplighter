// Telling the service by name after a step that changed what it should know:
// `secret.took` after a secret is put or removed, `connector.check` after a
// connector's sign-in, `site.took_sign_in` after a site's. The telling is an
// act, so it goes through the act runner like any other.

import LinkRecords
import Observation

/// The act that tells the service after one kind of step, and whether it
/// still has not been told.
///
/// There is one for each thing told about: each secret, connector or site
/// has its own, so a telling about one never stands for another.
///
/// Nothing is ever queued. When the act cannot go as the step ends, the page
/// says "Lamplighter has not been told yet", and the only way it is told
/// later is the owner's press on the control that tells it.
@MainActor @Observable
public final class TellAfterStep<
    Params: Codable & Sendable, Returns: Codable & Sendable
> {
    /// The act that tells, which the page draws as any act's control.
    public let act: ActControl<Params, Returns>
    /// Whether a step changed what the service should know and the service
    /// has not been told.
    public private(set) var notToldYet = false

    @ObservationIgnored private var toTell: Params?
    /// How many times a telling was held, so a telling that ends after a
    /// newer one was held does not clear it.
    @ObservationIgnored private var holds = 0

    /// Makes the telling for one call, sent through the source's runner.
    public init(runner: ActRunner, call: Call<Params, Returns>) {
        act = runner.control(for: call)
    }

    /// A step ended. After one that ran and said `ok`, the service is told
    /// at once. A step that failed or did not run changed nothing to tell.
    public func stepEnded(_ outcome: StepOutcome, tell params: Params) async {
        guard case .done = outcome else { return }
        await tell(params)
    }

    /// The owner pressed the control that tells it, once the link is back.
    public func tellNow() async {
        guard let toTell else { return }
        await tell(toTell)
    }

    private func tell(_ params: Params) async {
        // An earlier telling still on its way would take no new press, and
        // the new one would be lost without a word: it is held for the
        // owner instead.
        guard act.state.isAtAnEnd else {
            hold(params)
            return
        }
        let heldBefore = holds
        await act.press(params)
        if act.state == .ended(.notSent) {
            hold(params)
        } else if holds == heldBefore {
            toTell = nil
            notToldYet = false
        }
    }

    private func hold(_ params: Params) {
        toTell = params
        notToldYet = true
        holds += 1
    }
}
