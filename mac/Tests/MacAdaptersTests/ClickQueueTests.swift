// The queue of clicked notifications: each token given once and in order, a
// caller that stops waiting gets nil without losing a later click, and a new
// caller takes the place of one still waiting.

import Testing

@testable import MacAdapters

@Test(.timeLimit(.minutes(1))) func clicksAreGivenOnceInOrder() async {
    let queue = ClickQueue()
    await queue.clicked("first")
    await queue.clicked("second")
    #expect(await queue.next() == "first")
    #expect(await queue.next() == "second")
}

@Test(.timeLimit(.minutes(1))) func aCallerWaitingGetsTheNextClick() async {
    let queue = ClickQueue()
    let waiting = Task { await queue.next() }
    // Lets the caller begin to wait before the click.
    while await !queue.hasWaiting {
        await Task.yield()
    }
    await queue.clicked("made-up-token")
    #expect(await waiting.value == "made-up-token")
}

@Test(.timeLimit(.minutes(1))) func aCallerThatStopsWaitingGetsNilAndTheClickIsKept() async {
    let queue = ClickQueue()
    let waiting = Task { await queue.next() }
    while await !queue.hasWaiting {
        await Task.yield()
    }
    waiting.cancel()
    #expect(await waiting.value == nil)
    while await queue.hasWaiting {
        await Task.yield()
    }
    await queue.clicked("made-up-token")
    #expect(await queue.next() == "made-up-token")
}

@Test(.timeLimit(.minutes(1))) func aNewCallerTakesThePlaceOfOneStillWaiting() async {
    let queue = ClickQueue()
    let first = Task { await queue.next() }
    while await !queue.hasWaiting {
        await Task.yield()
    }
    let second = Task { await queue.next() }
    #expect(await first.value == nil)
    await queue.clicked("made-up-token")
    #expect(await second.value == "made-up-token")
}
