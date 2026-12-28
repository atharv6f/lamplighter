// One answer awaited from macOS, that whoever takes the question back can
// give in its place. macOS is not known to answer every ask that is taken
// back, and one ask in a test on a real Mac never was.

import Synchronization

/// Takes the first answer given and gives it to the one who waits. A later
/// one, such as a touch that lands after the ask was taken back, is dropped.
final class FirstAnswer<Answer: Sendable>: Sendable {
    private struct State {
        var given: Answer?
        var waiting: CheckedContinuation<Answer, Never>?
    }
    private let state = Mutex(State())

    /// Gives the answer, if none was given yet.
    func give(_ answer: Answer) {
        let waiting = state.withLock { state -> CheckedContinuation<Answer, Never>? in
            guard state.given == nil else { return nil }
            state.given = answer
            defer { state.waiting = nil }
            return state.waiting
        }
        waiting?.resume(returning: answer)
    }

    /// Waits for the first answer. One caller may wait.
    func wait() async -> Answer {
        await withCheckedContinuation { waiting in
            let given = state.withLock { state -> Answer? in
                if state.given == nil {
                    state.waiting = waiting
                }
                return state.given
            }
            if let given {
                waiting.resume(returning: given)
            }
        }
    }
}
