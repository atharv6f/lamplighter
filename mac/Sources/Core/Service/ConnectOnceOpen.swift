// Linking to a service the app has just started: the reader and the trial
// copy open their sockets a moment after their step, so the first tries may
// find nothing there.

import Ports

/// Tries the socket until it opens, waiting a little longer each time, for as
/// long as a service just started may take. Says whether the source linked.
/// Any answer but a socket that does not open ends the tries.
@MainActor func connectOnceOpen(_ source: Source, to socket: String, clock: any Clock) async
    -> Bool
{
    var waited = 0.0
    var wait = Limits.firstRetrySeconds
    while !Task.isCancelled {
        switch await source.client.connect(path: socket) {
        case .linked: return true
        case .notOpened: break
        default: return false
        }
        guard waited < Limits.socketOpensSeconds, await clock.wait(seconds: wait) else {
            return false
        }
        waited += wait
        wait = min(wait * 2, Limits.longestRetrySeconds)
    }
    return false
}
