// The receipt: the app's word to a source that a reply or a notice was shown
// on this Mac, so the service marks its outbox row sent. It is one of the two
// acts that do not start with the owner's press. It needs no confirmation and
// is never drawn.

import LinkRecords

/// Sends the receipts of one source, once for each `out_id` in a run of the
/// app.
///
/// A receipt that gets no answer goes again with the same request id, once
/// the link is back and while its row is still seen. A refused one is logged
/// by its reason and counts as not sent: it goes again the next time its row
/// is seen, at most once a minute.
@MainActor public final class Receipts {
    private let runner: ActRunner
    private let isSeen: @MainActor (OutId) -> Bool
    private var sent: Set<OutId> = []
    private var sending: Set<OutId> = []
    /// The request id of a receipt that got no answer, kept for its next send.
    private var requests: [OutId: RequestId] = [:]
    /// When each receipt was last refused, on the clock that keeps running in
    /// sleep.
    private var refusedAt: [OutId: Double] = [:]

    /// Makes the receipts of the source whose runner this is. `isSeen` says
    /// whether the row of an `out_id` drawn from this source is seen now.
    public init(runner: ActRunner, isSeen: @escaping @MainActor (OutId) -> Bool) {
        self.runner = runner
        self.isSeen = isSeen
    }

    /// The row of this `out_id` started to count as seen.
    public func seen(_ outId: OutId) {
        guard !sent.contains(outId), !sending.contains(outId) else { return }
        if let refused = refusedAt[outId],
            runner.clock.elapsed() - refused < Limits.receiptRetrySeconds
        {
            return
        }
        sending.insert(outId)
        Task {
            await send(outId)
            sending.remove(outId)
        }
    }

    /// Sends until the service answers or refuses, or until the link stays
    /// down or the row stops being seen.
    private func send(_ outId: OutId) async {
        let request = requests[outId] ?? runner.newRequest()
        requests[outId] = request
        let row = Calls.deliveryShown.row
        while true {
            let linked = await holds(within: Limits.tryAgainSeconds, clock: runner.clock) {
                [runner] in
                // Whether it may be sent is read first and always: it is the
                // observed part, whose change wakes the wait.
                let allowed = runner.maySend(row)
                return allowed && runner.client.isConnected
            }
            guard linked, isSeen(outId) else { return }
            let answer = await runner.client.sendAct(
                Calls.deliveryShown, DeliveryShownParams(outId: outId), request: request,
                confirm: nil
            ) { _ in }
            switch answer {
            case .answered:
                sent.insert(outId)
                requests[outId] = nil
                return
            case .refused(let refused):
                runner.logFault(row, reason: refused.reason)
                notTaken(outId)
                return
            case .notDecoded:
                // The client has logged it.
                notTaken(outId)
                return
            case .noAnswer, .notLinked:
                continue
            }
        }
    }

    /// The receipt counts as not sent. The next one is a new request, since
    /// the service would give this one's refusal again.
    private func notTaken(_ outId: OutId) {
        refusedAt[outId] = runner.clock.elapsed()
        requests[outId] = nil
    }
}
