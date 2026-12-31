// The slot for a press of the key that opens the app: a press before anyone
// waits is kept once, and a caller that stops waiting loses no later press.

import Testing

@testable import MacAdapters

@Test(.timeLimit(.minutes(1))) func aPressNobodyWaitedForIsGivenOnce() async {
    let slot = PressSlot()
    await slot.pressed()
    // Two presses before the window came up ask for one window.
    await slot.pressed()
    #expect(await slot.next())
    let waiting = Task { await slot.next() }
    while await !slot.hasWaiting { await Task.yield() }
    await slot.pressed()
    #expect(await waiting.value)
}

@Test(.timeLimit(.minutes(1))) func aCallerThatStopsWaitingLosesNoPress() async {
    let slot = PressSlot()
    let waiting = Task { await slot.next() }
    while await !slot.hasWaiting { await Task.yield() }
    waiting.cancel()
    #expect(await waiting.value == false)
    while await slot.hasWaiting { await Task.yield() }
    await slot.pressed()
    #expect(await slot.next())
}

@Test(.timeLimit(.minutes(1))) func aNewCallerTakesTheWaitingOnesPlace() async {
    let slot = PressSlot()
    let first = Task { await slot.next() }
    while await !slot.hasWaiting { await Task.yield() }
    let second = Task { await slot.next() }
    #expect(await first.value == false)
    await slot.pressed()
    #expect(await second.value)
}
