// A wait for a condition on observed state, such as the link coming back,
// with no polling: the condition is read again each time a value it read
// changes.

import Observation
import Ports

/// Waits until `condition` gives true or the seconds pass on the clock, and
/// says whether it held in time. `condition` is read again each time an
/// observed value it read changes. If the task is cancelled first, it gives
/// false.
@MainActor func holds(
    within seconds: Double, clock: any Clock, _ condition: @escaping @MainActor () -> Bool
) async -> Bool {
    let deadline = clock.elapsed() + seconds
    while !Task.isCancelled {
        let left = deadline - clock.elapsed()
        guard left > 0 else { return false }
        let change = OnceSignal()
        // The change is told before the value is written, so the condition
        // is read again in a later turn of the main actor, once it is.
        let now = withObservationTracking(condition) {
            Task { @MainActor in change.fire() }
        }
        if now { return true }
        let timer = Task { @MainActor in
            if await clock.wait(seconds: left) { change.fire() }
        }
        await change.wait()
        timer.cancel()
    }
    return false
}
