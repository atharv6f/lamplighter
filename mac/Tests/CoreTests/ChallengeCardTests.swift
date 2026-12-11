// A challenge's card: the confirming control stays disabled while a line is
// cut and unread, a cut line is read whole in pieces, and the control
// follows the level, the proof, the arming and the challenge running out.

@testable import Core
import Foundation
import LinkRecords
import TestKit
import Testing

private func line(_ words: String, cut: Bool = false) -> MarkedText {
    MarkedText(
        text: words, source: .harness, unseen: [], cut: cut,
        whole: cut ? BlobRef(id: "made-up-blob", bytes: 40) : nil)
}

private func challenge(_ level: ConfirmLevel, _ statement: [MarkedText]) -> Challenge {
    Challenge(
        id: ChallengeId(rawValue: "made-up-challenge"), level: level, statement: statement,
        accepts: [.presence], expiresAt: Time(Date(timeIntervalSince1970: 1_796_854_564)))
}

@MainActor private final class CardRig {
    let link: LoaderRig
    let clock = HandClock(startingAt: Date(timeIntervalSince1970: 1_796_854_504))

    init(listsTheRead: Bool = true) {
        link = LoaderRig(capabilities: listsTheRead ? ["link", "run_record"] : ["link"])
    }

    func card(_ level: ConfirmLevel, _ statement: [MarkedText]) -> ChallengeCard {
        ChallengeCard(challenge: challenge(level, statement), client: link.client, clock: clock)
    }

    /// Lets the card's second pass.
    func arm(_ card: ChallengeCard) async {
        card.armed.appeared()
        while clock.waitCount == 0, !Task.isCancelled {
            await Task.yield()
        }
        clock.advance(by: Limits.armedAfterSeconds)
        while !card.armed.isArmed, !Task.isCancelled {
            await Task.yield()
        }
    }
}

@MainActor private func confirming(_ card: ChallengeCard) -> ActState {
    .confirming(card.challenge)
}

@MainActor @Test(.timeLimit(.minutes(1))) func theConfirmingControlWaitsForEveryLineWhole() async {
    let rig = CardRig()
    let farEnd = await rig.link.connect()
    let card = rig.card(.press, [line("Rename the chat"), line("Its new name is", cut: true)])
    await rig.arm(card)
    #expect(card.confirming(confirming(card), pick: nil) == .linesNotWhole)
    async let shown: Void = card.showWhole(line: 1)
    let read = await sentCall(farEnd)
    #expect(read["method"] == .string("record.blob"))
    await farEnd.write(
        resultLine(
            callNumber(read),
            RecordBlobReturns(text: line("Its new name is Trip"), atPos: 1)))
    await shown
    #expect(card.lines[1] == line("Its new name is Trip"))
    #expect(card.everyLineWhole)
    #expect(card.confirming(confirming(card), pick: nil) == .notArmed)
    await rig.arm(card)
    #expect(card.confirming(confirming(card), pick: nil) == .enabled)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aCutLineIsReadInPiecesWithItsMarksInPlace() async {
    let rig = CardRig()
    let farEnd = await rig.link.connect()
    let card = rig.card(.press, [line("Pay ", cut: true)])
    async let shown: Void = card.showWhole(line: 0)
    let first = await sentCall(farEnd)
    await farEnd.write(
        resultLine(
            callNumber(first),
            RecordBlobReturns(text: line("Pay 😀"), nextOffset: 8, atPos: 1)))
    let second = await sentCall(farEnd)
    let marked = MarkedText(
        text: "\u{200B}me", source: .harness,
        unseen: [Unseen(start: 0, end: 1, name: "ZERO WIDTH SPACE")], cut: false)
    await farEnd.write(resultLine(callNumber(second), RecordBlobReturns(text: marked, atPos: 1)))
    await shown
    guard case .object(let params) = second["params"] else {
        Issue.record("no params")
        return
    }
    #expect(params["offset"] == .int(8))
    #expect(
        card.lines[0]
            == MarkedText(
                text: "Pay 😀\u{200B}me", source: .harness,
                unseen: [Unseen(start: 5, end: 6, name: "ZERO WIDTH SPACE")], cut: false))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aLineThatCannotBeReadWholeCannotBeConfirmed() async {
    let rig = CardRig()
    let farEnd = await rig.link.connect()
    let card = rig.card(.press, [line("Rename", cut: true)])
    await rig.arm(card)
    async let shown: Void = card.showWhole(line: 0)
    let read = await sentCall(farEnd)
    await farEnd.write(refusalLine(callNumber(read), kind: "invalid_input", reason: "no_such"))
    await shown
    #expect(card.cannotReadWhole)
    #expect(card.confirming(confirming(card), pick: nil) == .cannotReadWhole)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aPieceThatDoesNotMoveOnCannotBeReadWhole() async {
    let rig = CardRig()
    let farEnd = await rig.link.connect()
    let card = rig.card(.press, [line("Rename", cut: true)])
    async let shown: Void = card.showWhole(line: 0)
    let read = await sentCall(farEnd)
    await farEnd.write(
        resultLine(callNumber(read), RecordBlobReturns(text: line("Re"), nextOffset: 0, atPos: 1)))
    await shown
    #expect(card.cannotReadWhole)
    #expect(await rig.link.nextIsOnlyARead(farEnd))
}

@MainActor @Test(.timeLimit(.minutes(1))) func withoutTheReadListedACutLineCannotBeReadWhole() async
{
    let rig = CardRig(listsTheRead: false)
    let farEnd = await rig.link.connect()
    let card = rig.card(.press, [line("Rename", cut: true)])
    await card.showWhole(line: 0)
    #expect(card.cannotReadWhole)
    #expect(await rig.link.nextIsOnlyARead(farEnd))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aStrongChallengeNeedsAProofThisMacCanGive() async {
    let rig = CardRig()
    let card = rig.card(.strong, [line("Raise the cap")])
    await rig.arm(card)
    let state = confirming(card)
    #expect(card.confirming(state, pick: .presence) == .enabled)
    #expect(card.confirming(state, pick: .signature(key: "made-up-key")) == .enabled)
    #expect(card.confirming(state, pick: .needsThisMacsKey) == .needsThisMacsKey)
    #expect(card.confirming(state, pick: .cannotConfirmHere) == .cannotConfirmHere)
    #expect(card.confirming(state, pick: nil) == .cannotConfirmHere)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aStrongCardWaitsWhileItFindsItsProof() async {
    let rig = CardRig()
    let card = rig.card(.strong, [line("Raise the cap")])
    await rig.arm(card)
    let state = confirming(card)
    #expect(card.confirming(state) == .notArmed)
    card.picked(.cannotConfirmHere)
    #expect(card.confirming(state) == .cannotConfirmHere)
    card.picked(.presence)
    #expect(card.confirming(state) == .enabled)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aLevelThisAppDoesNotKnowNeedsANewerApp() async {
    let rig = CardRig()
    let card = rig.card(ConfirmLevel(rawValue: "made_up"), [line("Do it")])
    await rig.arm(card)
    #expect(card.confirming(confirming(card), pick: .presence) == .needsNewerApp)
}

@MainActor @Test func theControlFollowsTheAct() {
    let rig = CardRig()
    let card = rig.card(.press, [line("Rename")])
    #expect(card.confirming(confirming(card), pick: nil) == .notArmed)
    #expect(card.confirming(.ended(.ranOut), pick: nil) == .ranOut)
    #expect(card.confirming(.sending, pick: nil) == .notAsking)
    #expect(card.confirming(.ended(.cancelled), pick: nil) == .notAsking)
}
