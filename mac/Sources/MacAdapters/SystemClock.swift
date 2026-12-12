// The Mac's clock: the only place in the app that reads the time or waits.

import Foundation
import Ports

/// The wall clock, and a count of seconds that keeps running while the Mac
/// sleeps.
///
/// Swift's continuous clock is the count: it never goes back and does not
/// stop while the Mac is asleep, which is what a limit such as "a proof lives
/// 10 seconds" needs. Its suspending clock would stop in sleep.
public struct SystemClock: Clock {
    private let start = ContinuousClock.now

    /// A clock whose count starts now.
    public init() {}

    /// The time now, by the wall clock.
    public func now() -> Date {
        Date()
    }

    /// Seconds since the clock was made, counted through sleep.
    public func elapsed() -> Double {
        let gone = (ContinuousClock.now - start).components
        return Double(gone.seconds) + Double(gone.attoseconds) / 1e18
    }

    /// Waits the seconds on the count that runs through sleep. A sleep of
    /// a task can fail only by the task being cancelled, which the port says
    /// is the answer false.
    public func wait(seconds: Double) async -> Bool {
        do {
            try await Task.sleep(for: .seconds(seconds), clock: .continuous)
            return true
        } catch {
            return false
        }
    }

    /// The zone macOS has now. The zone that updates itself is read, since
    /// the one Foundation hands out first stays as it was when the app
    /// started.
    public func zone() -> String {
        TimeZone.autoupdatingCurrent.identifier
    }
}
