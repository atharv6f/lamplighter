// The reads whose answer goes into a table of the store, with the store's
// own function for each.

import LinkRecords

/// An answer that fills a table of the store. The loader applies it there and
/// keeps nothing of it.
public protocol StoreFilling: Sendable {
    /// Applies the answer to the store.
    @MainActor func fill(_ store: Store)
}

extension SessionListReturns: StoreFilling {
    /// Applies the page of sessions.
    public func fill(_ store: Store) { store.applyRead(self) }
}

extension SessionGetReturns: StoreFilling {
    /// Applies the session.
    public func fill(_ store: Store) { store.applyRead(self) }
}

extension SessionWaitingReturns: StoreFilling {
    /// Applies the waiting messages.
    public func fill(_ store: Store) { store.applyRead(self) }
}

extension FolderListReturns: StoreFilling {
    /// Applies the folders.
    public func fill(_ store: Store) { store.applyRead(self) }
}

extension AttentionListReturns: StoreFilling {
    /// Applies what needs the owner.
    public func fill(_ store: Store) { store.applyRead(self) }
}

extension OperationListReturns: StoreFilling {
    /// Applies the operations.
    public func fill(_ store: Store) { store.applyRead(self) }
}

extension StatusGetReturns: StoreFilling {
    /// Applies the status and the marks told with it.
    public func fill(_ store: Store) { store.applyRead(self) }
}

extension NoticeListReturns: StoreFilling {
    /// Applies the page of notices.
    public func fill(_ store: Store) { store.applyRead(self) }
}

extension KeyListReturns: StoreFilling {
    /// Applies the enrolled keys.
    public func fill(_ store: Store) { store.applyRead(self) }
}
