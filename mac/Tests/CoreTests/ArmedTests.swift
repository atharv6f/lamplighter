// A card or row takes a press one second after the latest of the events
// that arm it again, and not before, and never while its window is behind
// another.

import Core
import Foundation
import TestKit
import Testing

@MainActor private func armedAfterTheSecond(_ armed: Armed, _ clock: HandClock) async -> Bool {
    // A time limit cancels the test, and a loop that never asks would hold
    // it for ever.
    while clock.waitCount == 0, !Task.isCancelled {
        await Task.yield()
    }
    clock.advance(by: Limits.armedAfterSeconds - 0.001)
    guard !armed.isArmed, clock.waitCount == 1 else { return false }
    clock.advance(by: 0.001)
    while !armed.isArmed, !Task.isCancelled {
        await Task.yield()
    }
    return armed.isArmed
}

@MainActor @Test(.timeLimit(.minutes(1))) func aCardIsArmedOneSecondAfterItAppears() async {
    let clock = HandClock(startingAt: Date(timeIntervalSince1970: 1_796_854_504))
    let armed = Armed(clock: clock)
    #expect(!armed.isArmed)
    armed.appeared()
    #expect(!armed.isArmed)
    #expect(await armedAfterTheSecond(armed, clock))
}

@MainActor @Test(.timeLimit(.minutes(1))) func eachEventArmsTheCardAgainFromZero() async {
    let events: [(String, @MainActor (Armed) -> Void)] = [
        ("front", { $0.windowCameToFront() }),
        ("moved", { $0.moved() }),
        ("changed", { $0.recordChanged() }),
        ("appeared", { $0.appeared() }),
    ]
    for (name, event) in events {
        let clock = HandClock(startingAt: Date(timeIntervalSince1970: 1_796_854_504))
        let armed = Armed(clock: clock)
        armed.appeared()
        #expect(await armedAfterTheSecond(armed, clock), "\(name)")
        event(armed)
        #expect(!armed.isArmed, "\(name)")
        #expect(await armedAfterTheSecond(armed, clock), "\(name)")
    }
}

@MainActor @Test(.timeLimit(.minutes(1))) func anEventInsideTheSecondStartsItAgain() async {
    let clock = HandClock(startingAt: Date(timeIntervalSince1970: 1_796_854_504))
    let armed = Armed(clock: clock)
    armed.appeared()
    while clock.waitCount == 0, !Task.isCancelled {
        await Task.yield()
    }
    clock.advance(by: 0.5)
    armed.moved()
    #expect(await armedAfterTheSecond(armed, clock))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aCardThatIsGoneIsNotArmed() async {
    let clock = HandClock(startingAt: Date(timeIntervalSince1970: 1_796_854_504))
    let armed = Armed(clock: clock)
    armed.appeared()
    #expect(await armedAfterTheSecond(armed, clock))
    armed.gone()
    #expect(!armed.isArmed)
    #expect(clock.waitCount == 0)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aCardWhoseWindowIsBehindIsOffUntilItComesToFront()
    async
{
    let clock = HandClock(startingAt: Date(timeIntervalSince1970: 1_796_854_504))
    let armed = Armed(clock: clock)
    armed.appeared()
    #expect(await armedAfterTheSecond(armed, clock))
    // The owner went to another app: the card is drawn off at once, so the
    // click that brings the window back does not find it on.
    armed.windowWentBehind()
    #expect(!armed.isArmed)
    #expect(clock.waitCount == 0)
    // While behind, nothing starts the second, however long it waits.
    armed.moved()
    armed.recordChanged()
    armed.appeared()
    await settle()
    clock.advance(by: Limits.armedAfterSeconds * 5)
    await settle()
    #expect(!armed.isArmed)
    #expect(clock.waitCount == 0)
    armed.windowCameToFront()
    #expect(!armed.isArmed)
    #expect(await armedAfterTheSecond(armed, clock))
}

/// Lets any task the card started run as far as it can.
@MainActor private func settle() async {
    for _ in 0..<100 {
        await Task.yield()
    }
}

@MainActor @Test(.timeLimit(.minutes(1))) func quickClicksNeverLandOnACardThatComesUnderThem()
    async
{
    let clock = HandClock(startingAt: Date(timeIntervalSince1970: 1_796_854_504))
    let armed = Armed(clock: clock)
    armed.appeared()
    while clock.waitCount == 0, !Task.isCancelled { await Task.yield() }
    clock.advance(by: Limits.armedAfterSeconds - 0.1)
    armed.pressedEarly()
    #expect(await armedAfterTheSecond(armed, clock))
    // A press on a card that takes one doesn't put it off.
    armed.pressedEarly()
    #expect(armed.isArmed)
}
