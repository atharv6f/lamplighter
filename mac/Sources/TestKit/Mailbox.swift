// A queue that one task takes from and any task puts into, with a wait for
// the next item. The fakes below are built on it.

/// A queue with a wait: items come out in the order they went in, and once it
/// is closed and empty, `take` gives nil.
public actor Mailbox<Item: Sendable> {
    private var items: [Item] = []
    private var isClosed = false
    private var waiting: CheckedContinuation<Item?, Never>?

    /// Makes an empty, open queue.
    public init() {}

    /// Puts an item in. Gives false, and drops it, once the queue is closed.
    @discardableResult
    public func put(_ item: Item) -> Bool {
        guard !isClosed else { return false }
        if let waiter = waiting {
            waiting = nil
            waiter.resume(returning: item)
        } else {
            items.append(item)
        }
        return true
    }

    /// Closes the queue. Items already in it can still be taken.
    public func close() {
        isClosed = true
        if let waiter = waiting {
            waiting = nil
            waiter.resume(returning: nil)
        }
    }

    /// Whether the queue was closed.
    public var closed: Bool { isClosed }

    /// Takes the next item, waiting for one, or gives nil once the queue is
    /// closed and empty, or when the waiting task is cancelled. Only one task
    /// may wait at a time.
    public func take() async -> Item? {
        if !items.isEmpty {
            return items.removeFirst()
        }
        if isClosed || Task.isCancelled {
            return nil
        }
        precondition(waiting == nil, "Two tasks waited on one mailbox")
        // A test's time limit cancels its task. Ending the wait then turns a
        // fake that never answers into a failed test, not a hung run.
        return await withTaskCancellationHandler {
            await withCheckedContinuation { waiting = $0 }
        } onCancel: {
            Task { await self.endWait() }
        }
    }

    private func endWait() {
        if let waiter = waiting {
            waiting = nil
            waiter.resume(returning: nil)
        }
    }
}
