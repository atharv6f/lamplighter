// The checks every `Clock` passes: the Mac's own and the hand-moved one alike.

import Foundation
import Ports
import Testing

/// Runs every check of `Clock`. `passTime` lets that many seconds pass: a real
/// clock waits them, a hand-moved one is moved.
public func checkClock(_ clock: any Clock, passTime: @escaping @Sendable (Double) async -> Void)
    async
{
    await elapsedNeverGoesBack(clock, passTime: passTime)
    await aWaitOfNothingEndsAtOnce(clock)
    await aWaitEndsOnceItsTimeHasPassed(clock, passTime: passTime)
    await aCancelledWaitEndsAndSaysSo(clock)
    theZoneIsOneTheZoneDatabaseKnows(clock)
}

private func elapsedNeverGoesBack(_ clock: any Clock, passTime: (Double) async -> Void) async {
    let first = clock.elapsed()
    await passTime(0.01)
    let second = clock.elapsed()
    #expect(second >= first + 0.01)
}

private func aWaitOfNothingEndsAtOnce(_ clock: any Clock) async {
    #expect(await clock.wait(seconds: 0))
}

private func aWaitEndsOnceItsTimeHasPassed(
    _ clock: any Clock, passTime: @escaping @Sendable (Double) async -> Void
) async {
    let start = clock.elapsed()
    let waiting = Task { await clock.wait(seconds: 0.05) }
    await passTime(0.05)
    #expect(await waiting.value)
    #expect(clock.elapsed() >= start + 0.05)
}

private func aCancelledWaitEndsAndSaysSo(_ clock: any Clock) async {
    let waiting = Task { await clock.wait(seconds: 3600) }
    waiting.cancel()
    #expect(await waiting.value == false)
}

private func theZoneIsOneTheZoneDatabaseKnows(_ clock: any Clock) {
    #expect(TimeZone(identifier: clock.zone()) != nil)
}
