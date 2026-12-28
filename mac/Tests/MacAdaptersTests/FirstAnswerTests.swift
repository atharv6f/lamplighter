// The answer that comes first is the one that counts, whoever waits when.

import Testing

@testable import MacAdapters

@Test func theFirstAnswerCountsAndALaterOneIsDropped() async {
    let answer = FirstAnswer<Bool>()
    answer.give(false)
    // A touch that lands after the ask was taken back.
    answer.give(true)
    #expect(await answer.wait() == false)
}

@Test(.timeLimit(.minutes(1))) func anAnswerGivenLaterEndsTheWait() async {
    let answer = FirstAnswer<Int>()
    async let found = answer.wait()
    await Task.yield()
    answer.give(7)
    #expect(await found == 7)
}
