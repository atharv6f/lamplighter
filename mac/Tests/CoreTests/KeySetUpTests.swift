// Setting up this Mac's key against a service the test plays: what is
// signed, which key is offered and enrolled, what each refusal of the
// enrolment leaves on the page, and when the app forgets a key.

import Foundation
import LinkRecords
import TestKit
import Testing

@testable import Core

/// The first key the keys in memory make.
private let firstKey = String(repeating: "0", count: 63) + "1"
/// The second key the keys in memory make.
private let secondKey = String(repeating: "0", count: 63) + "2"

/// A text to sign with characters outside plain ASCII and a line break, so
/// "byte for byte" means more than letters.
private let madeUpText = "made-up enrolment\nkey é 2026-12-12T04:20:00Z"

private func enrolment(
    _ id: String = "made-up-try", key: String = firstKey, endsAt seconds: Double = 300
) -> KeyOfferReturns {
    KeyOfferReturns(
        enrolment: Enrolment(
            id: ChallengeId(rawValue: id), key: key, sign: madeUpText,
            expiresAt: Time(Date(timeIntervalSince1970: 1_796_854_504 + seconds))),
        atPos: 3)
}

private func signingKey(_ id: String) -> SigningKey {
    SigningKey(
        id: id, publicKey: "bWFkZS11cA==", algorithm: "p256_sha256", anchor: .adminFile,
        enrolledAt: Time(Date(timeIntervalSince1970: 1_796_854_504)), lastUsedAt: nil, uses: 0)
}

private func params(_ line: [String: Json]) -> [String: Json] {
    guard case .object(let params) = line["params"] else { return [:] }
    return params
}

private func string(_ value: Json?) -> String? {
    guard case .string(let text) = value else { return nil }
    return text
}

/// Answers the next call, which must be the one named, and gives its line.
@discardableResult
private func answer(
    _ method: String, with result: some Encodable, at farEnd: PipeFarEnd
) async -> [String: Json] {
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string(method))
    await farEnd.write(resultLine(callNumber(line), result))
    return line
}

/// Refuses the next call with the reason, and gives its line.
@discardableResult
private func refuse(_ reason: String, at farEnd: PipeFarEnd) async -> [String: Json] {
    let line = await sentCall(farEnd)
    await farEnd.write(refusalLine(callNumber(line), madeUpRefusal(reason, kind: .invalidInput)))
    return line
}

/// A set-up whose key is made and offered, at the second move.
@MainActor private func offeredSetUp(_ rig: ActRig, _ farEnd: PipeFarEnd) async -> KeySetUp {
    let setUp = KeySetUp(acts: rig.runner, loader: rig.link.loader)
    async let started: Void = setUp.start()
    await answer("key.offer", with: enrolment(), at: farEnd)
    await started
    return setUp
}

@MainActor @Test(.timeLimit(.minutes(1))) func theOfferCarriesThePublicHalfThePortGave() async {
    let rig = ActRig(capabilities: ["link", "signed_confirmation"])
    let farEnd = await rig.link.connect()
    let setUp = KeySetUp(acts: rig.runner, loader: rig.link.loader)
    async let started: Void = setUp.start()
    let offer = await answer("key.offer", with: enrolment(), at: farEnd)
    await started
    #expect(
        string(params(offer)["public_key"])
            == Data("made-up public half 1".utf8).base64EncodedString())
    #expect(setUp.key?.id == firstKey)
    #expect(setUp.step == .offered)
}

@MainActor @Test(.timeLimit(.minutes(1))) func theEnrolmentsTextIsSignedByteForByte() async {
    let rig = ActRig(capabilities: ["link", "signed_confirmation"])
    let farEnd = await rig.link.connect()
    let setUp = await offeredSetUp(rig, farEnd)
    async let tried: Void = setUp.tryKey()
    let enroll = await answer(
        "key.enroll", with: KeyEnrollReturns(key: signingKey(firstKey), atPos: 4), at: farEnd)
    await tried
    let signature = string(params(enroll)["signature"]).flatMap { Data(base64Encoded: $0) }
    // The keys in memory sign as the key's id, a colon, and the bytes.
    #expect(signature.map(Array.init) == Array("\(firstKey):".utf8) + Array(madeUpText.utf8))
    #expect(string(params(enroll)["enrolment"]) == "made-up-try")
    #expect(await rig.keys.reasons == ["try this Mac's new key"])
    #expect(setUp.step == .enrolled)
    #expect(rig.link.store.enrolledKeys?.map(\.id) == [firstKey])
}

@MainActor @Test(.timeLimit(.minutes(1))) func aTryForAnotherKeyStopsTheSetUp() async {
    let rig = ActRig(capabilities: ["link", "signed_confirmation"])
    let farEnd = await rig.link.connect()
    let setUp = KeySetUp(acts: rig.runner, loader: rig.link.loader)
    async let started: Void = setUp.start()
    await answer("key.offer", with: enrolment(key: "made-up-other-key"), at: farEnd)
    await started
    #expect(setUp.problem == .otherKey)
    #expect(setUp.step == .notStarted)
    #expect(setUp.key == nil)
    // The key made for it is forgotten, and nothing was signed.
    #expect(await rig.keys.heldKeys() == [])
    #expect(await rig.keys.reasons == [])
    #expect(rig.log.events.contains { $0.name == "act_not_taken" })
}

@MainActor @Test(.timeLimit(.minutes(1))) func eachRefusalOfTheEnrolmentDrawsItsRow() async {
    let cases: [(String, (MarkedText?) -> KeySetUpProblem)] = [
        ("not_anchored", KeySetUpProblem.notAnchored),
        ("proof_refused", KeySetUpProblem.proofRefused),
        ("challenge_gone", KeySetUpProblem.tryGone),
    ]
    for (reason, row) in cases {
        let rig = ActRig(capabilities: ["link", "signed_confirmation"])
        let farEnd = await rig.link.connect()
        let setUp = await offeredSetUp(rig, farEnd)
        async let tried: Void = setUp.tryKey()
        await refuse(reason, at: farEnd)
        await tried
        let message = MarkedText(text: "made-up words", source: .harness, unseen: [], cut: false)
        #expect(setUp.problem == row(message), "\(reason)")
        // Each stays at the second move, with the key still being set up.
        #expect(setUp.step == .offered, "\(reason)")
        #expect(setUp.facts.problem == .setUp(row(message)), "\(reason)")
    }
}

@MainActor @Test(.timeLimit(.minutes(1))) func aTryTheServiceLetGoIsOfferedAgainOnTheNextPress()
    async
{
    for reason in ["proof_refused", "challenge_gone"] {
        let rig = ActRig(capabilities: ["link", "signed_confirmation"])
        let farEnd = await rig.link.connect()
        let setUp = await offeredSetUp(rig, farEnd)
        async let first: Void = setUp.tryKey()
        await refuse(reason, at: farEnd)
        await first
        async let second: Void = setUp.tryKey()
        let offer = await answer("key.offer", with: enrolment("made-up-try-2"), at: farEnd)
        let enroll = await answer(
            "key.enroll", with: KeyEnrollReturns(key: signingKey(firstKey), atPos: 5),
            at: farEnd)
        await second
        #expect(offer["method"] == .string("key.offer"), "\(reason)")
        #expect(string(params(enroll)["enrolment"]) == "made-up-try-2", "\(reason)")
        #expect(setUp.step == .enrolled, "\(reason)")
    }
}

@MainActor @Test(.timeLimit(.minutes(1))) func aTryThatRanOutIsOfferedAgainOnTheSamePress()
    async
{
    let rig = ActRig(capabilities: ["link", "signed_confirmation"])
    let farEnd = await rig.link.connect()
    let setUp = await offeredSetUp(rig, farEnd)
    // The service keeps a try for 300 seconds.
    rig.clock.setWallClock(to: Date(timeIntervalSince1970: 1_796_854_504 + 300))
    async let tried: Void = setUp.tryKey()
    await answer("key.offer", with: enrolment("made-up-try-2", endsAt: 600), at: farEnd)
    let enroll = await answer(
        "key.enroll", with: KeyEnrollReturns(key: signingKey(firstKey), atPos: 5), at: farEnd)
    await tried
    #expect(string(params(enroll)["enrolment"]) == "made-up-try-2")
    #expect(setUp.step == .enrolled)
    // One key, offered twice: no second key was made.
    #expect(await rig.keys.heldKeys() == [firstKey])
}

@MainActor @Test(.timeLimit(.minutes(1))) func aCancelledTouchSendsNothingAndStaysAtTheTry()
    async
{
    let rig = ActRig(
        capabilities: ["link", "signed_confirmation"],
        keys: KeysInMemory(waitForOwner: true))
    let farEnd = await rig.link.connect()
    let setUp = await offeredSetUp(rig, farEnd)
    async let tried: Void = setUp.tryKey()
    while !(await rig.keys.isAsking) {
        await Task.yield()
    }
    #expect(setUp.step == .trying)
    await rig.keys.cancel()
    await tried
    #expect(setUp.step == .offered)
    #expect(setUp.problem == nil)
    #expect(rig.link.client.isConnected)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aMacThatCannotMakeAKeySaysSoInPlaceOfTheButton()
    async
{
    let rig = ActRig(
        capabilities: ["link", "signed_confirmation"], keys: KeysInMemory(possible: false))
    _ = await rig.link.connect()
    let setUp = KeySetUp(acts: rig.runner, loader: rig.link.loader)
    await setUp.start()
    #expect(setUp.step == .notStarted)
    #expect(setUp.facts.problem == .setUp(.cannotMakeKey))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aNewKeyBeingSetUpLeavesTheKeyInUseInPlace()
    async
{
    let rig = ActRig(capabilities: ["link", "signed_confirmation"])
    let farEnd = await rig.link.connect()
    let setUp = await offeredSetUp(rig, farEnd)
    async let tried: Void = setUp.tryKey()
    await answer(
        "key.enroll", with: KeyEnrollReturns(key: signingKey(firstKey), atPos: 4), at: farEnd)
    await tried
    // "Set up a new key": a second key is made and offered.
    let second = String(repeating: "0", count: 63) + "2"
    async let started: Void = setUp.start()
    await answer("key.offer", with: enrolment("made-up-try-2", key: second), at: farEnd)
    await started
    #expect(setUp.key?.id == second)
    #expect(Set(await rig.keys.heldKeys()) == [firstKey, second])
    #expect(rig.link.store.enrolledKeys?.map(\.id) == [firstKey])
    // The runner still signs with the key in use.
    #expect(await rig.runner.pick(accepts: [.signature]) == .signature(key: firstKey))
}

@MainActor @Test(.timeLimit(.minutes(1))) func afterARemovalTheAppForgetsOnlyAKeyNoLongerListed()
    async
{
    let rig = ActRig(capabilities: ["link", "signed_confirmation"])
    let farEnd = await rig.link.connect()
    let setUp = await offeredSetUp(rig, farEnd)
    async let tried: Void = setUp.tryKey()
    await answer(
        "key.enroll", with: KeyEnrollReturns(key: signingKey(firstKey), atPos: 4), at: farEnd)
    await tried
    // The service still lists the key: the anchor was not changed yet.
    async let stillThere: Void = setUp.ranRemoval()
    await answer(
        "key.took",
        with: KeyTookReturns(keys: [signingKey(firstKey)], proofs: [.signature], atPos: 5),
        at: farEnd)
    await stillThere
    #expect(await rig.keys.heldKeys() == [firstKey])
    // Now it lists none.
    async let gone: Void = setUp.ranRemoval()
    await answer(
        "key.took", with: KeyTookReturns(keys: [], proofs: [.presence], atPos: 6), at: farEnd)
    await gone
    #expect(await rig.keys.heldKeys() == [])
    #expect(rig.link.store.enrolledKeys == [])
}

@MainActor @Test(.timeLimit(.minutes(1))) func theKeyBeingSetUpIsNeverForgotten() async {
    let rig = ActRig(capabilities: ["link", "signed_confirmation"])
    let farEnd = await rig.link.connect()
    let setUp = await offeredSetUp(rig, farEnd)
    async let took: Void = setUp.ranRemoval()
    await answer(
        "key.took", with: KeyTookReturns(keys: [], proofs: [.presence], atPos: 5), at: farEnd)
    await took
    #expect(await rig.keys.heldKeys() == [firstKey])
}

@MainActor @Test(.timeLimit(.minutes(1))) func aKeyWhoseOfferDidNotGoIsKeptForTheNextPress()
    async
{
    let rig = ActRig(capabilities: ["link", "signed_confirmation"])
    let farEnd = await rig.link.connect()
    let setUp = KeySetUp(acts: rig.runner, loader: rig.link.loader)
    async let started: Void = setUp.start()
    await refuse("not_offered", at: farEnd)
    await started
    #expect(setUp.step == .notStarted)
    async let took: Void = setUp.ranRemoval()
    await answer(
        "key.took", with: KeyTookReturns(keys: [], proofs: [.presence], atPos: 5), at: farEnd)
    await took
    #expect(await rig.keys.heldKeys() == [firstKey])
    async let again: Void = setUp.start()
    await answer("key.offer", with: enrolment(), at: farEnd)
    await again
    #expect(setUp.step == .offered)
    #expect(await rig.keys.heldKeys() == [firstKey])
}

/// Waits for the next call and drops the link before it is answered. Acts
/// may not be sent until the link is back. Gives the call that was sent.
@MainActor private func dropBeforeTheAnswer(_ rig: ActRig, _ farEnd: PipeFarEnd) async -> [String:
    Json]
{
    let sent = await sentCall(farEnd)
    rig.sendSwitch.mayBeSent = false
    await farEnd.close()
    return sent
}

/// Brings the link back with no repeat by itself, so only "Try again" sends
/// the act again.
@MainActor private func linkBackWithNoRepeat(_ rig: ActRig) async -> PipeFarEnd {
    rig.runner.macWillSleep()
    return await rig.linkBack()
}

@MainActor @Test(.timeLimit(.minutes(1))) func anEnrolmentWithNoAnswerGoesAgainOnTryAgain() async {
    let rig = ActRig(capabilities: ["link", "signed_confirmation"])
    let farEnd = await rig.link.connect()
    let setUp = await offeredSetUp(rig, farEnd)
    async let tried: Void = setUp.tryKey()
    let first = await dropBeforeTheAnswer(rig, farEnd)
    await tried
    let back = await linkBackWithNoRepeat(rig)
    #expect(setUp.step == .offered)
    #expect(
        setUp.facts.problem
            == .act(
                .enroll,
                ActAfter(
                    lead: ActWords.notConfirmed, offers: [.tryAgain, .seeWhatWasSaved])))
    async let again: Void = setUp.tryAgain(.enroll)
    let second = await answer(
        "key.enroll", with: KeyEnrollReturns(key: signingKey(firstKey), atPos: 5), at: back)
    await again
    #expect(requestId(second) == requestId(first))
    #expect(setUp.step == .enrolled)
}

@MainActor @Test(.timeLimit(.minutes(1))) func anOfferWithNoAnswerGoesAgainOnTryAgain() async {
    let rig = ActRig(capabilities: ["link", "signed_confirmation"])
    let farEnd = await rig.link.connect()
    let setUp = KeySetUp(acts: rig.runner, loader: rig.link.loader)
    async let started: Void = setUp.start()
    let first = await dropBeforeTheAnswer(rig, farEnd)
    await started
    let back = await linkBackWithNoRepeat(rig)
    #expect(setUp.step == .notStarted)
    async let again: Void = setUp.tryAgain(.offer)
    let second = await answer("key.offer", with: enrolment(), at: back)
    await again
    #expect(requestId(second) == requestId(first))
    #expect(setUp.step == .offered)
    #expect(setUp.facts.newKey?.id == firstKey)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aRemovalWithNoAnswerGoesAgainOnTryAgain() async {
    let keys = KeysInMemory()
    _ = await keys.makeKey()
    let rig = ActRig(capabilities: ["link", "signed_confirmation"], keys: keys)
    let farEnd = await rig.link.connect()
    let setUp = KeySetUp(acts: rig.runner, loader: rig.link.loader)
    setUp.showRemoval()
    async let took: Void = setUp.ranRemoval()
    let first = await dropBeforeTheAnswer(rig, farEnd)
    await took
    let back = await linkBackWithNoRepeat(rig)
    #expect(await keys.heldKeys() == [firstKey])
    async let again: Void = setUp.tryAgain(.took)
    let second = await answer(
        "key.took", with: KeyTookReturns(keys: [], proofs: [.presence], atPos: 5), at: back)
    await again
    #expect(requestId(second) == requestId(first))
    #expect(await keys.heldKeys() == [])
    #expect(setUp.facts.removal == nil)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aTryOfferedAgainForAnotherKeyStopsTheSetUp() async {
    let rig = ActRig(capabilities: ["link", "signed_confirmation"])
    let farEnd = await rig.link.connect()
    let setUp = await offeredSetUp(rig, farEnd)
    rig.clock.setWallClock(to: Date(timeIntervalSince1970: 1_796_854_504 + 300))
    async let tried: Void = setUp.tryKey()
    await answer("key.offer", with: enrolment("made-up-try-2", key: "made-up-other"), at: farEnd)
    await tried
    #expect(setUp.problem == .otherKey)
    #expect(setUp.step == .notStarted)
    #expect(await rig.keys.heldKeys() == [])
    // Not stuck: "Set up" makes and offers a new key.
    async let started: Void = setUp.start()
    await answer("key.offer", with: enrolment(key: secondKey), at: farEnd)
    await started
    #expect(setUp.step == .offered)
}

@MainActor @Test(.timeLimit(.minutes(1)))
func aReadOfTheKeysSentBeforeAnEnrolmentNeverMakesTheAppForgetTheNewKey() async {
    let rig = ActRig(capabilities: ["link", "signed_confirmation", "notices"])
    let farEnd = await rig.link.connect()
    let setUp = await offeredSetUp(rig, farEnd)
    async let opened: Void = setUp.pageOpened()
    var staleRead: [String: Json] = [:]
    for _ in 0..<2 {
        let line = await sentCall(farEnd)
        if line["method"] == .string("key.list") {
            staleRead = line
        } else {
            await farEnd.write(
                resultLine(callNumber(line), NoticeListReturns(notices: [], atPos: 3)))
        }
    }
    async let tried: Void = setUp.tryKey()
    await answer(
        "key.enroll", with: KeyEnrollReturns(key: signingKey(firstKey), atPos: 5), at: farEnd)
    await answer(
        "key.list",
        with: KeyListReturns(
            keys: [signingKey(firstKey)], anchors: [.adminFile], proofs: [.signature], atPos: 5),
        at: farEnd)
    await tried
    #expect(setUp.step == .enrolled)
    // The read sent before the enrolment answers last, without the new key.
    await farEnd.write(
        resultLine(
            callNumber(staleRead),
            KeyListReturns(keys: [], anchors: [.adminFile], proofs: [.signature], atPos: 3)))
    await opened
    #expect(await rig.keys.heldKeys() == [firstKey])
}

/// An act runner on a link to a trial copy, which signs with the keys given.
@MainActor private func trialCopy(_ keys: KeysInMemory) async -> (KeySetUp, PipeFarEnd) {
    let store = Store()
    let transport = PipeTransport(listeningOn: [loaderSocket])
    let clock = HandClock(startingAt: Date(timeIntervalSince1970: 1_796_854_504))
    let trial = LinkRole(rawValue: "trial")
    let client = LinkClient(
        store: store, transport: transport, clock: clock, log: LogList(), role: trial,
        appVersion: "0.0.1")
    async let connecting = client.connect(path: loaderSocket)
    let farEnd = await transport.nextFarEnd()
    await answer(
        "link.hello",
        with: LinkHelloReturns(
            protocol: 1, minor: 0, role: trial, capabilities: ["link", "signed_confirmation"],
            limits: LinkLimits(frameBytes: 1_048_576, page: 200, textChars: 16_000),
            owner: OwnerFacts(phonePaired: false), proofs: [], codeRevision: "made-up"),
        at: farEnd)
    _ = await connecting
    let runner = ActRunner(
        client: client, ids: CountingIds(), clock: clock, log: LogList(),
        presence: ScriptedPresence(), signer: keys, maySend: { _ in true })
    let loader = ReadLoader(client: client, store: store, clock: clock)
    return (KeySetUp(acts: runner, loader: loader), farEnd)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aTrialCopysAnswerNeverMakesTheAppForgetAKey() async {
    let keys = KeysInMemory()
    _ = await keys.makeKey()
    let (setUp, farEnd) = await trialCopy(keys)
    async let took: Void = setUp.ranRemoval()
    await answer(
        "key.took", with: KeyTookReturns(keys: [], proofs: [.presence], atPos: 5), at: farEnd)
    await took
    #expect(await keys.heldKeys() == [firstKey])
}

@MainActor @Test(.timeLimit(.minutes(1))) func openingThePageForgetsAKeyTheServiceDoesNotList()
    async
{
    let keys = KeysInMemory()
    _ = await keys.makeKey()
    _ = await keys.makeKey()
    let rig = ActRig(capabilities: ["link", "signed_confirmation", "notices"], keys: keys)
    let farEnd = await rig.link.connect()
    let setUp = KeySetUp(acts: rig.runner, loader: rig.link.loader)
    async let opened: Void = setUp.pageOpened()
    // The two reads go together, in either order.
    for _ in 0..<2 {
        let line = await sentCall(farEnd)
        if line["method"] == .string("key.list") {
            await farEnd.write(
                resultLine(
                    callNumber(line),
                    KeyListReturns(
                        keys: [signingKey(firstKey)], anchors: [.adminFile], proofs: [.signature],
                        atPos: 3)))
        } else {
            await farEnd.write(
                resultLine(callNumber(line), NoticeListReturns(notices: [], atPos: 3)))
        }
    }
    await opened
    #expect(await keys.heldKeys() == [firstKey])
}

@MainActor @Test(.timeLimit(.minutes(1))) func emptyingAStrandedAnchorGoesBackToTouchIdAlone()
    async
{
    let rig = ActRig(capabilities: ["link", "signed_confirmation"])
    let farEnd = await rig.link.connect()
    // The anchor holds a key that was never tried: no key is enrolled, yet
    // the service takes only a signature.
    rig.link.store.applyRead(
        KeyListReturns(keys: [], anchors: [.adminFile], proofs: [.signature], atPos: 2))
    let setUp = KeySetUp(acts: rig.runner, loader: rig.link.loader)
    async let took: Void = setUp.ranRemoval()
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("key.took"))
    // While "I ran it" is on its way, the page says so, though "Remove" was
    // never pressed.
    #expect(setUp.facts.removal == KeyRemoval(sending: true))
    await farEnd.write(
        resultLine(callNumber(line), KeyTookReturns(keys: [], proofs: [.presence], atPos: 3)))
    await took
    #expect(setUp.facts.removal == nil)
    #expect(rig.link.store.keyProofs == [.presence])
}
