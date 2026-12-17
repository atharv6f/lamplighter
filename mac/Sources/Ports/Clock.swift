// The port for time. No code in the core reads the time or waits by itself, so
// a test moves the time by hand.

import Foundation

/// The time now, and waits.
///
/// What a caller can rely on:
/// - `now()` is the wall clock. It may jump when the owner sets the Mac's time.
/// - `elapsed()` never goes back, and keeps counting while the Mac sleeps. A
///   limit such as "a proof lives 10 seconds" is counted on it.
/// - `wait(seconds:)` returns once that many seconds have passed on `elapsed()`,
///   and gives true. If the task is cancelled first, it returns soon after and
///   gives false.
/// - `zone()` is the Mac's time zone now, by a name the zone database knows,
///   such as `America/Los_Angeles`. It changes when the owner travels.
public protocol Clock: Sendable {
    /// The time now, by the wall clock.
    func now() -> Date
    /// Seconds counted from a fixed point, which never go back.
    func elapsed() -> Double
    /// Waits the seconds, and says whether it waited them all.
    func wait(seconds: Double) async -> Bool
    /// The Mac's time zone now, by its name.
    func zone() -> String
}
