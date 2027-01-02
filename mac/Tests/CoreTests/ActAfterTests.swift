// What a control shows under itself after its act: the table of answers'
// lines and presses, the two kinds of "Try again", and the ends that say
// nothing was sent.

@testable import Core
import LinkRecords
import Testing

private let words = MarkedText(text: "made-up words", source: .harness, unseen: [], cut: false)

private func refusedShowing(_ shows: RefusalShows, fault: Bool = false) -> ActState {
    let data = ErrorData(kind: .denied, effect: .none, reason: "made_up", message: words)
    return .refused(ActRefusal(refusal: data, shows: shows, isFault: fault))
}

private func after(_ state: ActState, canTryAgain: Bool = true) -> ActAfter? {
    actAfter(state, canTryAgain: canTryAgain, proofNotPossible: false)
}

@Test func noAnswerOffersTheSameActAgainOnlyWhileItCanBeSent() {
    #expect(after(.notConfirmed)?.offers == [.tryAgain, .seeWhatWasSaved])
    #expect(after(.notConfirmed, canTryAgain: false)?.offers == [.seeWhatWasSaved])
    #expect(after(.notConfirmed)?.lead == ActWords.notConfirmed)
}

@Test func eachRefusalShowsTheMessageWithTheTablesPresses() {
    #expect(after(refusedShowing(.message)) == ActAfter(message: words))
    #expect(after(refusedShowing(.messageAndTryAgain))?.offers == [.pressAgain])
    #expect(after(refusedShowing(.workGoingOn))?.offers == [.openWorkingChat, .pressAgain])
    #expect(after(refusedShowing(.didNotWork))?.lead == ActWords.didNotWork)
    #expect(after(refusedShowing(.notKnownWhetherDone))?.lead == ActWords.notKnownWhetherDone)
    #expect(after(refusedShowing(.startAgain))?.offers == [])
    #expect(after(refusedShowing(.message, fault: true))?.fault == true)
    let unread = ActState.refused(
        ActRefusal(refusal: nil, shows: .notKnownWhetherDone, isFault: false))
    #expect(after(unread) == ActAfter(lead: ActWords.notKnownWhetherDone))
}

@Test func anEndSaysNothingWasSentOnlyWhereTheOwnerDidNotEndIt() {
    #expect(after(.ended(.ranOut))?.lead == ActWords.ranOut)
    #expect(after(.ended(.linkDropped))?.lead == ActWords.linkDropped)
    #expect(after(.ended(.recordChanged))?.lead == ActWords.recordChanged)
    for quiet in [ActEnd.notSent, .cancelled, .left, .forgotten] {
        #expect(after(.ended(quiet)) == nil)
    }
    for quiet in [ActState.ready, .sending, .proving, .done] {
        #expect(after(quiet) == nil)
    }
}

@Test func aProofThisMacCannotGiveIsSaidWhereverTheActGoesBackTo() {
    for state in [ActState.ready, .confirming(madeUpChallenge(.strong)), .ended(.cancelled)] {
        #expect(
            actAfter(state, canTryAgain: true, proofNotPossible: true)?.lead
                == ActWords.proofNotPossible)
        #expect(after(state) == nil)
    }
    #expect(actAfter(.sending, canTryAgain: true, proofNotPossible: true) == nil)
}

@Test func aStartSaysItsMessageIsGoingAndNamesItWhenNoAnswerCame() {
    func start(_ state: ActState, canTryAgain: Bool = true) -> ActAfter? {
        startAfter(state, canTryAgain: canTryAgain, proofNotPossible: false)
    }
    #expect(start(.sending) == ActAfter(lead: StartWords.sending))
    #expect(
        start(.notConfirmed)
            == ActAfter(lead: StartWords.notConfirmed, offers: [.tryAgain, .seeWhatWasSaved]))
    #expect(start(.notConfirmed, canTryAgain: false)?.offers == [.seeWhatWasSaved])
    // Any other state is as every act shows it.
    #expect(
        start(refusedShowing(.messageAndTryAgain)) == after(refusedShowing(.messageAndTryAgain)))
    #expect(start(.ended(.ranOut)) == after(.ended(.ranOut)))
    #expect(start(.done) == nil)
}
