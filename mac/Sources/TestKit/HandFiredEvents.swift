// The Mac's events, fired by a test's hand.

import Ports

/// A fake `MacEvents`: an event happens when a test fires it.
public actor HandFiredEvents: MacEvents {
    private let events = Mailbox<MacEvent>()

    /// Makes a source with nothing fired.
    public init() {}

    /// Gives the next event fired.
    public func next() async -> MacEvent? {
        await events.take()
    }

    /// Fires an event.
    public func fire(_ event: MacEvent) async {
        await events.put(event)
    }
}
