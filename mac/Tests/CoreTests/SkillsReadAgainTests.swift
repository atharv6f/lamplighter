// When a page of skills or improvement reads again after its own acts.

@testable import Core
import Testing

private let changed = ActState.refused(
    ActRefusal(refusal: nil, shows: .changedSinceShown, isFault: false))
private let saidOnly = ActState.refused(ActRefusal(refusal: nil, shows: .message, isFault: false))

@Test func aPageReadsAgainWhenAnActIsForgottenOrRefusedAsChanged() {
    #expect(skillsReadAgain(was: [.notConfirmed], now: [.ended(.forgotten)]))
    #expect(skillsReadAgain(was: [.sending, .ready], now: [.sending, changed]))
}

@Test func aPageKeepsWhatItShowsWhenNoActsEndSaysToReadAgain() {
    #expect(!skillsReadAgain(was: [.sending], now: [saidOnly]))
    #expect(!skillsReadAgain(was: [.sending], now: [.done]))
    #expect(!skillsReadAgain(was: [.proving], now: [.ended(.cancelled)]))
}

@Test func aPageReadsAgainOnceForOneEndNotAtEachDrawing() {
    #expect(!skillsReadAgain(was: [changed], now: [changed]))
    #expect(!skillsReadAgain(was: [.ended(.forgotten)], now: [.ended(.forgotten)]))
}

@Test func aSecondActsEndReadsAgainWhileTheFirstStillShows() {
    #expect(skillsReadAgain(was: [changed, .sending], now: [changed, .ended(.forgotten)]))
}

@Test func aPageWithNoActRunnerNeverReadsAgainFromItsActs() {
    #expect(!skillsReadAgain(was: [nil, nil], now: [nil, nil]))
}
