// A clock that moves only when a test moves it.

import Foundation
import Ports

/// A fake `Clock`. Time stands still until `advance(by:)` moves it, and a wait
/// ends when the time it waits for is reached.
///
/// The clock is shared by the code under test and the test itself, from many
/// tasks, so its state is kept behind a lock.
public final class HandClock: Clock, @unchecked Sendable {
    private let lock = NSLock()
    private var wallTime: Date
    private var count = 0.0
    private var nextWaiter = 0
    private var waiters: [Int: (until: Double, resume: CheckedContinuation<Bool, Never>)] = [:]
    private let zoneName: String

    /// Makes a clock that starts at the time given, on a Mac in the zone
    /// given.
    public init(startingAt start: Date, zone: String = "UTC") {
        wallTime = start
        zoneName = zone
    }

    /// The zone it was made with.
    public func zone() -> String {
        zoneName
    }

    /// The time now.
    public func now() -> Date {
        lock.withLock { wallTime }
    }

    /// Seconds moved since the clock was made.
    public func elapsed() -> Double {
        lock.withLock { count }
    }

    /// Waits until the clock has been moved the seconds on, or the task is
    /// cancelled.
    public func wait(seconds: Double) async -> Bool {
        let id = lock.withLock {
            nextWaiter += 1
            return nextWaiter
        }
        return await withTaskCancellationHandler {
            await withCheckedContinuation { continuation in
                let ready: Bool? = lock.withLock {
                    if Task.isCancelled { return false }
                    if seconds <= 0 { return true }
                    waiters[id] = (count + seconds, continuation)
                    return nil
                }
                if let ready {
                    continuation.resume(returning: ready)
                }
            }
        } onCancel: {
            let waiter = lock.withLock { waiters.removeValue(forKey: id) }
            waiter?.resume.resume(returning: false)
        }
    }

    /// Moves the clock on, and ends every wait whose time has come, in the
    /// order of their times.
    public func advance(by seconds: Double) {
        let due = lock.withLock {
            wallTime += seconds
            count += seconds
            let due = waiters.filter { $0.value.until <= count }
            for id in due.keys {
                waiters.removeValue(forKey: id)
            }
            return due.values.sorted { $0.until < $1.until }
        }
        for waiter in due {
            waiter.resume.resume(returning: true)
        }
    }

    /// Sets the wall clock, as the owner setting the Mac's time would. The count
    /// of elapsed seconds does not move.
    public func setWallClock(to time: Date) {
        lock.withLock { wallTime = time }
    }

    /// How many waits have not ended, so a test can move the clock once
    /// everything it expects is waiting.
    public var waitCount: Int {
        lock.withLock { waiters.count }
    }
}
