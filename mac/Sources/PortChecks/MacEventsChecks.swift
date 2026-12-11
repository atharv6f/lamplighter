// The checks every `MacEvents` passes: the Mac's, fed by notices the test
// posts, and the hand-fired one alike.

import Ports
import Testing

/// Runs every check of `MacEvents`. `fire` makes an event happen.
public func checkMacEvents(
    _ events: any MacEvents, fire: @escaping @Sendable (MacEvent) async -> Void
) async {
    for event in MacEvent.allCases {
        await fire(event)
    }
    for event in MacEvent.allCases {
        #expect(await events.next() == event)
    }
    let waiting = Task { await events.next() }
    waiting.cancel()
    #expect(await waiting.value == nil)
}
