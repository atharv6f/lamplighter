// A signal fired once, that one task may wait for and stop waiting for when
// it is cancelled, while whatever fires it carries on.

/// Fired once, for one task that may wait for it.
@MainActor final class OnceSignal {
    private var fired = false
    private var waiter: CheckedContinuation<Void, Never>?

    /// Fires the signal. The waiting task, if any, goes on.
    func fire() {
        fired = true
        waiter?.resume()
        waiter = nil
    }

    /// Waits until the signal fires, or the waiting task is cancelled.
    func wait() async {
        await withTaskCancellationHandler {
            await withCheckedContinuation { continuation in
                if fired || Task.isCancelled {
                    continuation.resume()
                } else {
                    waiter = continuation
                }
            }
        } onCancel: {
            Task { @MainActor in self.fire() }
        }
    }
}
