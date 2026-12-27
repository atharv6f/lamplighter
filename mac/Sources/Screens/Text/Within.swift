// A wait with a time limit, for a web page that may never answer. A call to
// one can't be cancelled, so its answer is let go when it comes too late.

/// The work's answer, or nil once the time is over, which `late` is told of
/// first.
@MainActor func within<Answer: Sendable>(
    _ limit: Duration, _ work: @escaping @MainActor @Sendable () async -> Answer?,
    late: @escaping @MainActor @Sendable () -> Void
) async -> Answer? {
    let first = FirstAnswer<Answer>()
    return await withCheckedContinuation { continuation in
        first.continuation = continuation
        Task { @MainActor in first.give(await work()) }
        Task { @MainActor in
            try? await Task.sleep(for: limit)
            if first.give(nil) { late() }
        }
    }
}

/// The first of two answers to a wait: the work's, or the time limit's.
@MainActor private final class FirstAnswer<Answer: Sendable> {
    var continuation: CheckedContinuation<Answer?, Never>?

    /// Gives the answer, and whether it was the first.
    @discardableResult func give(_ answer: Answer?) -> Bool {
        guard let continuation else { return false }
        self.continuation = nil
        continuation.resume(returning: answer)
        return true
    }
}
