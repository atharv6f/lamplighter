// The phone settings page: "Pair" only while no phone is paired, "Unpair"
// only while one is, the code to send while a pairing is open, and the
// switch that copies what needs the owner to the phone.

import Foundation
import LinkRecords
import TestKit
import Testing

@testable import Core

private let now = Date(timeIntervalSince1970: 1_796_854_504)
private let facts = LinkFacts(hello: MadeUp.hello(["link", "watch", "settings", "phone"]))

private func phone(_ record: Phone) -> ReadState<PhoneGetReturns> {
    .loaded(PhoneGetReturns(phone: record, rev: Rev(rawValue: "made-up-phone"), atPos: 2))
}

private let settings: ReadState<SettingsGetReturns> = .loaded(
    SettingsGetReturns(
        settings: OwnerSettings(
            defaultMode: .auto, noticesToPhone: true, traceViewerUp: false,
            dayFollowsZone: false),
        rev: Rev(rawValue: "made-up-rev"), atPos: 3))

@MainActor private func page(
    _ read: ReadState<PhoneGetReturns>, state: WatcherState = .serving,
    presses: SetPhonePresses = SetPhonePresses(acts: nil)
) -> SetPhoneState {
    setPhoneState(
        SetPhoneInputs(state: state, phone: read, settings: settings, facts: facts, now: now),
        presses: presses)
}

@MainActor @Test func aPairedPhoneOffersUnpairAndNoPair() {
    let shown = page(phone(Phone(paired: true, since: Time(now), tokenSet: true)))
    #expect(shown.pairing == .paired)
    #expect(shown.unpair.may == .yes)
    #expect(shown.pair.may == .leftOut)
    #expect(shown.sendsNotices == true)
}

@MainActor @Test func noPhoneOffersPairAndNoUnpair() {
    let shown = page(phone(Phone(paired: false, tokenSet: false)))
    #expect(shown.pairing == .notPaired(tokenSet: false))
    #expect(shown.pair.may == .yes)
    #expect(shown.unpair.may == .leftOut)
}

@MainActor @Test func anOpenPairingShowsItsCodeUntilItEnds() {
    let open = Phone(
        paired: false, tokenSet: true, pairingCode: "made-up-code",
        pairingEnds: Time(now.addingTimeInterval(240)))
    let shown = page(phone(open))
    #expect(
        shown.pairing == .open(code: RecordText("made-up-code", look: .mono), timeLeft: "4 min"))
    #expect(shown.pair.may == .leftOut)
    let ended = Phone(
        paired: false, tokenSet: true, pairingCode: "made-up-code",
        pairingEnds: Time(now.addingTimeInterval(-1)))
    #expect(page(phone(ended)).pairing == .notPaired(tokenSet: true))
}

@MainActor @Test func aPairingIsNotOfferedWhileTheServiceCannotTakeIt() {
    let shown = page(phone(Phone(paired: false, tokenSet: true)), state: .starting)
    #expect(shown.pair.may == .disabled(.starting))
    #expect(page(.loading).pairing == .loading)
    #expect(page(.loading).pair.may == .leftOut)
    #expect(page(.failed(.noAnswer)).pairing == .couldNotRead)
}

@MainActor @Test(.timeLimit(.minutes(1))) func theCodeOfAPairingJustOpenedShowsBeforeTheReadMoves()
    async
{
    let rig = ActRig(capabilities: ["link", "phone"])
    let farEnd = await rig.link.connect()
    let presses = SetPhonePresses(acts: rig.runner)
    async let paired: Void = presses.startPairing()
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("phone.pair"))
    let opened = Phone(
        paired: false, tokenSet: true, pairingCode: "made-up-code",
        pairingEnds: Time(now.addingTimeInterval(300)))
    await farEnd.write(resultLine(callNumber(line), PhonePairReturns(phone: opened, atPos: 5)))
    await paired
    let shown = page(phone(Phone(paired: false, tokenSet: true)), presses: presses)
    #expect(
        shown.pairing == .open(code: RecordText("made-up-code", look: .mono), timeLeft: "5 min"))
}

@MainActor @Test(.timeLimit(.minutes(1))) func theSwitchSendsOnlyWhetherNoticesGoToThePhone()
    async
{
    let rig = ActRig(capabilities: ["link", "settings"])
    let farEnd = await rig.link.connect()
    let presses = SetPhonePresses(acts: rig.runner)
    async let sent: Void = presses.sendNotices(
        false, shownRev: Rev(rawValue: "made-up-rev"), stillAsShown: { true })
    let line = await sentCall(farEnd)
    guard case .object(let params) = line["params"] else {
        Issue.record("no params")
        return
    }
    #expect(line["method"] == .string("settings.set"))
    #expect(params["notices_to_phone"] == .bool(false))
    #expect(params["rev"] == .string("made-up-rev"))
    #expect(params["zone"] == nil)
    await farEnd.write(
        resultLine(
            callNumber(line),
            SettingsSetReturns(
                settings: OwnerSettings(
                    defaultMode: .auto, noticesToPhone: false, traceViewerUp: false,
                    dayFollowsZone: false), atPos: 4)))
    await sent
}

@MainActor @Test func theNoteSaysWhereTheStrongerConfirmationIsGivenAsTheServiceSays() {
    func note(_ proofs: [ProofKind]?) -> String {
        let facts = proofs.map {
            LinkFacts(hello: MadeUp.hello(["link", "watch", "settings", "phone"], proofs: $0))
        }
        let read = phone(Phone(paired: true, since: Time(now), tokenSet: true))
        return setPhoneState(
            SetPhoneInputs(
                state: .serving, phone: read, settings: settings, facts: facts, now: now),
            presses: SetPhonePresses(acts: nil)
        ).note.text
    }
    // Before a key is anchored the service takes the question's code.
    #expect(note([.presence, .code]).hasSuffix("four-digit code typed for that one question."))
    // Once one is, only a signature this Mac makes.
    #expect(note([.signature]).hasSuffix("only this Mac's Touch ID or password gives it."))
    #expect(!note([.signature]).contains("four-digit"))
    // Before the hello says, the note says nothing of the phone's part.
    #expect(note(nil) == SetPhoneWords.note.text)
    #expect(note([]) == SetPhoneWords.note.text)
}
