// The signed confirmation's page built from the store and the set-up: the
// new key's name as the port gave it, every enrolled key with when it was
// set up and used, the notice of the last one, and nothing on a source that
// is not the owner's own service.

import Foundation
import LinkRecords
import Ports
import TestKit
import Testing

@testable import Core

/// 2:15 PM on Dec 9, 2026, UTC: the canvas's time.
private let quarterPast = Date(timeIntervalSince1970: 1_796_825_700)
private let utc = DrawingZone(ownerZone: "UTC", orThisMacs: "UTC")

private let madeUpId = "4f2a91c7" + String(repeating: "e", count: 56)
/// A made-up public half of the real size: 65 bytes, the uncompressed form.
private let madeUpHalf: [UInt8] = [4] + Array(repeating: 7, count: 64)
private let madeUpKey = MadeKey(id: madeUpId, publicKey: madeUpHalf)

/// A signer that makes one key with a made-up id of the real form.
private actor OneMadeUpKey: KeySigner {
    func heldKeys() -> [String] { [madeUpId] }
    func makeKey() -> KeyMaking {
        .made(madeUpKey)
    }
    func sign(_ bytes: [UInt8], withKey id: String, reason: String) -> Signing { .cancelled }
    func stopAsking() {}
    func forget(key id: String) {}
}

private func key(_ id: String, uses: Int = 0, lastUsedAt: Date? = nil) -> SigningKey {
    SigningKey(
        id: id, publicKey: "bWFkZS11cA==", algorithm: "p256_sha256", anchor: .adminFile,
        enrolledAt: Time(quarterPast), lastUsedAt: lastUsedAt.map(Time.init), uses: uses)
}

@MainActor private func page(
    _ store: Store, _ setUp: KeySetUp, held: [String] = [madeUpId], role: LinkRole = .service
) -> KeyPageState {
    let facts = setUp.facts
    return keyPageState(
        role: role, store: store,
        setUp: KeySetUpFacts(
            step: facts.step, newKey: facts.newKey, held: held, removal: facts.removal,
            problem: facts.problem),
        zone: utc, now: quarterPast)
}

@MainActor @Test(.timeLimit(.minutes(1))) func theNewKeysNameIsTheOneThePortGave() async {
    let rig = ActRig(capabilities: ["link", "signed_confirmation"])
    let runner = ActRunner(
        client: rig.link.client, ids: CountingIds(), clock: rig.clock, log: rig.log,
        presence: ScriptedPresence(), signer: OneMadeUpKey(), maySend: { _ in true })
    let farEnd = await rig.link.connect()
    rig.link.store.applyRead(
        KeyListReturns(keys: [], anchors: [], proofs: [.presence], atPos: 2))
    let setUp = KeySetUp(acts: runner, loader: rig.link.loader)
    async let started: Void = setUp.start()
    let offer = await sentCall(farEnd)
    await farEnd.write(
        resultLine(
            callNumber(offer),
            KeyOfferReturns(
                enrolment: Enrolment(
                    id: ChallengeId(rawValue: "made-up-try"), key: madeUpId, sign: "made-up",
                    expiresAt: Time(quarterPast.addingTimeInterval(300))),
                atPos: 3)))
    await started
    guard case .steps(let steps) = page(rig.link.store, setUp) else {
        Issue.record("Not the steps")
        return
    }
    #expect(steps.newKey == RecordText("4f2a 91c7"))
    #expect(steps.made == .made)
    #expect(steps.registered == .waitingForMacOS)
    #expect(steps.addCommand == anchorAddCommand(keyId: madeUpId, publicKey: madeUpHalf))
    #expect(steps.tried == .next)
    #expect(steps.start == nil)
}

@MainActor @Test func beforeAnyKeyThePageIsTheStepsWithSetUp() {
    let rig = ActRig(capabilities: ["link", "signed_confirmation"])
    rig.link.store.applyRead(
        KeyListReturns(keys: [], anchors: [], proofs: [.presence], atPos: 3))
    let setUp = KeySetUp(acts: rig.runner, loader: rig.link.loader)
    #expect(
        page(rig.link.store, setUp)
            == .steps(
                KeySteps(
                    made: .none, registered: .none, tried: .none, newKey: nil, addCommand: nil,
                    emptyAnchor: nil,
                    start: .setUp(sending: false), problem: nil)))
}

@MainActor @Test func everyEnrolledKeyIsListedAndOnlyThisMacsIsInUse() {
    let rig = ActRig(capabilities: ["link", "signed_confirmation"])
    let other = "9b0d33e1" + String(repeating: "a", count: 56)
    rig.link.store.applyRead(
        KeyListReturns(
            keys: [
                key(madeUpId),
                key(other, uses: 3, lastUsedAt: quarterPast.addingTimeInterval(-86_400 * 2)),
            ],
            anchors: [.adminFile], proofs: [.signature], atPos: 3))
    let setUp = KeySetUp(acts: rig.runner, loader: rig.link.loader)
    guard case .done(let done) = page(rig.link.store, setUp) else {
        Issue.record("Not the keys in use")
        return
    }
    #expect(
        done.keys == [
            KeyRow(
                shortName: RecordText("4f2a 91c7"),
                line: "Set up today at 2:15 PM, and tried once. Not used for a question yet.",
                onThisMac: true),
            KeyRow(
                shortName: RecordText("9b0d 33e1"),
                line:
                    "Set up today at 2:15 PM, and tried once. Used for 3 questions, the last on Dec 7, 2:15 PM.",
                onThisMac: false),
        ])
    #expect(done.removal == nil)
    #expect(done.notice == nil)
}

@MainActor @Test func theNewestNoticeOfAKeySetUpIsShownWithWhereItWent() {
    let rig = ActRig(capabilities: ["link", "signed_confirmation", "notices"])
    let store = rig.link.store
    store.applyRead(
        KeyListReturns(keys: [key(madeUpId)], anchors: [], proofs: [.signature], atPos: 3))
    let text = MarkedText(
        text: "A key for the stronger confirmation was set up on this Mac", source: .harness,
        unseen: [], cut: false)
    let older = MarkedText(text: "made-up older", source: .harness, unseen: [], cut: false)
    store.applyRead(
        NoticeListReturns(
            notices: [
                Notice(
                    id: ItemId(rawValue: "made-up-1"), at: Time(quarterPast),
                    noticeKind: .keyEnrolled,
                    text: text, needsYou: false, toPhone: true),
                Notice(
                    id: ItemId(rawValue: "made-up-2"),
                    at: Time(quarterPast.addingTimeInterval(-60)),
                    noticeKind: .keyEnrolled, text: older, needsYou: false, toPhone: false),
                Notice(
                    id: ItemId(rawValue: "made-up-3"), at: Time(quarterPast.addingTimeInterval(60)),
                    noticeKind: .safeMode, text: older, needsYou: true, toPhone: false),
            ],
            atPos: 4))
    let setUp = KeySetUp(acts: rig.runner, loader: rig.link.loader)
    guard case .done(let done) = page(store, setUp) else {
        Issue.record("Not the keys in use")
        return
    }
    #expect(
        done.notice == KeyNotice(text: text, line: "At 2:15 PM. It shows here, and on your phone."))
}

@MainActor @Test func removingShowsHowAndTheControlThatTellsTheService() {
    let rig = ActRig(capabilities: ["link", "signed_confirmation"])
    rig.link.store.applyRead(
        KeyListReturns(keys: [key(madeUpId)], anchors: [], proofs: [.signature], atPos: 3))
    let setUp = KeySetUp(acts: rig.runner, loader: rig.link.loader)
    setUp.showRemoval()
    guard case .done(let done) = page(rig.link.store, setUp) else {
        Issue.record("Not the keys in use")
        return
    }
    #expect(done.removal == KeyRemoval(sending: false))
    #expect(done.removeCommands == [anchorRemoveCommand(keyId: madeUpId)].compactMap { $0 })
    #expect(done.removeCommands.count == 1)
}

@MainActor @Test func aSourceThatIsNotTheOwnersServiceShowsNoKey() {
    let rig = ActRig(capabilities: ["link", "signed_confirmation"])
    rig.link.store.applyRead(
        KeyListReturns(keys: [key(madeUpId)], anchors: [], proofs: [.signature], atPos: 3))
    let setUp = KeySetUp(acts: rig.runner, loader: rig.link.loader)
    #expect(page(rig.link.store, setUp, role: LinkRole(rawValue: "trial")) == .notHere)
    #expect(page(rig.link.store, setUp, role: .reader) == .notHere)
}

@MainActor @Test func aProblemAtTheTryIsDrawnUnderTheStepsWithTheTryStillOffered() {
    let rig = ActRig(capabilities: ["link", "signed_confirmation"])
    rig.link.store.applyRead(
        KeyListReturns(keys: [], anchors: [], proofs: [.presence], atPos: 3))
    let message = MarkedText(text: "made-up words", source: .harness, unseen: [], cut: false)
    let facts = KeySetUpFacts(
        step: .offered, newKey: madeUpKey, problem: .setUp(.notAnchored(message)))
    #expect(
        keyPageState(
            role: .service, store: rig.link.store, setUp: facts, zone: utc, now: quarterPast)
            == .steps(
                KeySteps(
                    made: .made, registered: .waitingForMacOS, tried: .next,
                    newKey: RecordText("4f2a 91c7"),
                    addCommand: anchorAddCommand(keyId: madeUpId, publicKey: madeUpHalf),
                    emptyAnchor: nil, start: nil,
                    problem: .setUp(.notAnchored(message)))))
}

@MainActor @Test func whileTheKeyIsTriedItsCommandStaysOnShow() {
    let rig = ActRig(capabilities: ["link", "signed_confirmation"])
    rig.link.store.applyRead(
        KeyListReturns(keys: [], anchors: [], proofs: [.presence], atPos: 3))
    let facts = KeySetUpFacts(step: .trying, newKey: madeUpKey)
    #expect(
        keyPageState(
            role: .service, store: rig.link.store, setUp: facts, zone: utc, now: quarterPast)
            == .steps(
                KeySteps(
                    made: .made, registered: .none, tried: .working,
                    newKey: RecordText("4f2a 91c7"),
                    addCommand: anchorAddCommand(keyId: madeUpId, publicKey: madeUpHalf),
                    emptyAnchor: nil, start: nil, problem: nil)))
}

@MainActor @Test func aMacThatCannotMakeAKeyHasNoSetUpButton() {
    let rig = ActRig(capabilities: ["link", "signed_confirmation"])
    rig.link.store.applyRead(
        KeyListReturns(keys: [], anchors: [], proofs: [.presence], atPos: 3))
    let facts = KeySetUpFacts(problem: .setUp(.cannotMakeKey))
    #expect(
        keyPageState(
            role: .service, store: rig.link.store, setUp: facts, zone: utc, now: quarterPast)
            == .steps(
                KeySteps(
                    made: .none, registered: .none, tried: .none, newKey: nil, addCommand: nil,
                    emptyAnchor: nil,
                    start: .cannotMakeKey, problem: nil)))
}

@MainActor @Test func noSetUpIsOfferedBeforeTheKeysAreRead() {
    let rig = ActRig(capabilities: ["link", "signed_confirmation"])
    #expect(
        keyPageState(
            role: .service, store: rig.link.store, setUp: KeySetUpFacts(), zone: utc,
            now: quarterPast) == .reading)
}

@Test func aPictureGivesTheSetUpByNamesLedByTheArea() {
    let facts = KeySetUpFacts(pictured: [
        "signed_confirmation.step": .string("offered"),
        "signed_confirmation.new_key": .string(madeUpId),
        "signed_confirmation.new_key_public": .string(Data(madeUpHalf).base64EncodedString()),
        "signed_confirmation.held": .array([.string(madeUpId)]),
        "signed_confirmation.removal_shown": .bool(true),
    ])
    #expect(
        facts
            == KeySetUpFacts(
                step: .offered, newKey: madeUpKey, held: [madeUpId],
                removal: KeyRemoval(sending: false)))
    #expect(KeySetUpFacts(pictured: [:]) == KeySetUpFacts())
}

@MainActor @Test func anAnchorHoldingAKeyNeverTriedOffersToBeEmptied() {
    let rig = ActRig(capabilities: ["link", "signed_confirmation"])
    rig.link.store.applyRead(
        KeyListReturns(keys: [], anchors: [.adminFile], proofs: [.signature], atPos: 3))
    #expect(
        keyPageState(
            role: .service, store: rig.link.store, setUp: KeySetUpFacts(), zone: utc,
            now: quarterPast)
            == .steps(
                KeySteps(
                    made: .none, registered: .none, tried: .none, newKey: nil, addCommand: nil,
                    emptyAnchor: AnchorEmptying(command: anchorEmptyCommand, sending: false),
                    start: .setUp(sending: false), problem: nil)))
    let sending = KeySetUpFacts(removal: KeyRemoval(sending: true))
    guard
        case .steps(let steps) = keyPageState(
            role: .service, store: rig.link.store, setUp: sending, zone: utc, now: quarterPast)
    else {
        Issue.record("Not the steps")
        return
    }
    #expect(steps.emptyAnchor?.sending == true)
}

@MainActor @Test func anAnchorIsNotStrandedWhileTouchIdAloneIsTakenOrAKeyIsBeingSetUp() {
    let rig = ActRig(capabilities: ["link", "signed_confirmation"])
    rig.link.store.applyRead(
        KeyListReturns(keys: [], anchors: [.adminFile], proofs: [.presence, .signature], atPos: 3))
    #expect(steps(rig.link.store, KeySetUpFacts())?.emptyAnchor == nil)
    rig.link.store.applyRead(
        KeyListReturns(keys: [], anchors: [.adminFile], proofs: [.signature], atPos: 4))
    #expect(
        steps(rig.link.store, KeySetUpFacts(step: .offered, newKey: madeUpKey))?.emptyAnchor == nil)
    #expect(steps(rig.link.store, KeySetUpFacts(step: .making))?.emptyAnchor == nil)
}

@MainActor private func steps(_ store: Store, _ facts: KeySetUpFacts) -> KeySteps? {
    guard
        case .steps(let steps) = keyPageState(
            role: .service, store: store, setUp: facts, zone: utc, now: quarterPast)
    else { return nil }
    return steps
}
