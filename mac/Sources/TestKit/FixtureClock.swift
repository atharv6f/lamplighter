// The trial app's clock on a fixture: its wall time starts at the fixture's
// own time, so the screen shows the times the fixture was written for, and
// then runs with a real count, so a card arms after its second and a
// challenge runs out as it would.

import Foundation
import Ports

/// A `Clock` whose wall time is the fixture's time plus the seconds counted
/// by another clock since it was made.
public struct FixtureClock: Clock {
    private let start: Date
    private let counting: any Clock
    private let counted: Double

    /// A clock at the fixture's time, counting on the clock given.
    public init(startingAt start: Date, counting: any Clock) {
        self.start = start
        self.counting = counting
        counted = counting.elapsed()
    }

    /// The fixture's time, moved on by what was counted since.
    public func now() -> Date {
        start.addingTimeInterval(elapsed())
    }

    /// Seconds counted since the clock was made.
    public func elapsed() -> Double {
        counting.elapsed() - counted
    }

    /// Waits on the counting clock.
    public func wait(seconds: Double) async -> Bool {
        await counting.wait(seconds: seconds)
    }

    /// A fixed zone, so a fixture draws the same on every Mac.
    public func zone() -> String {
        "UTC"
    }
}
