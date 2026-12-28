// Setting up this Mac's key, move by move. The Mac makes a key and offers
// its public half to the service, which answers with a text made for this one
// try. The owner puts the public half into the anchor as an administrator.
// Then one touch signs the text with the new key, which shows the service
// that the app really holds the key in the anchor.
//
// Removing a key also goes through the anchor: the owner takes it out, and
// the app tells the service so. The app forgets a key it holds only once the
// owner's own service no longer lists it.

import Foundation
import LinkRecords
import Observation
import Ports

/// Where a set-up is.
public enum KeySetUpStep: Sendable, Equatable {
    /// Nothing was pressed yet, or the last set-up ended.
    case notStarted
    /// The key is being made and offered.
    case making
    /// The key is made and offered: it waits to be put in the anchor and tried.
    case offered
    /// The owner is asked to touch, or the signature is on its way.
    case trying
    /// The service took the key into use.
    case enrolled
}

/// Why a set-up stopped short, as the page says it under the steps.
public enum KeySetUpProblem: Sendable, Equatable {
    /// This Mac cannot make such a key: it has no security chip.
    case cannotMakeKey
    /// This Mac holds two keys already.
    case twoKeysHeld
    /// The service's try names another key than the one made. The set-up
    /// stopped: the text it asks to sign is not this key's.
    case otherKey
    /// The key is not in the anchor yet. The service's message says so.
    case notAnchored(MarkedText?)
    /// The service did not take the signature. "Try again" offers the key
    /// anew.
    case proofRefused(MarkedText?)
    /// The try ran out or was replaced. The next press offers the key anew.
    case tryGone(MarkedText?)
    /// This Mac cannot sign with the new key.
    case cannotSign
}

/// The three acts of the page, so a "Try again" under one goes again as
/// a new press of the move that sent it.
public enum KeyAct: Sendable, Equatable {
    case offer, enroll, took
}

/// What the page draws of a set-up, as plain values, so a picture can give
/// them without a live set-up.
public struct KeySetUpFacts: Sendable, Equatable {
    /// Where the set-up is.
    public let step: KeySetUpStep
    /// The key being set up, as the port gave it, while it is offered or
    /// tried.
    public let newKey: MadeKey?
    /// The keys this Mac holds.
    public let held: [String]
    /// The removal, once "Remove" is pressed, or while "I ran it" is on its
    /// way, as after emptying the anchor from the steps.
    public let removal: KeyRemoval?
    /// Why the set-up or the last act did not go through.
    public let problem: KeyProblem?

    /// Facts as given; a page before any set-up by default.
    public init(
        step: KeySetUpStep = .notStarted, newKey: MadeKey? = nil, held: [String] = [],
        removal: KeyRemoval? = nil, problem: KeyProblem? = nil
    ) {
        self.step = step
        self.newKey = newKey
        self.held = held
        self.removal = removal
        self.problem = problem
    }
}

/// What the page says after a set-up or a removal that did not go through.
public enum KeyProblem: Sendable, Equatable {
    /// The set-up's own reason.
    case setUp(KeySetUpProblem)
    /// An act's lines by the table of answers, with the act they are under.
    case act(KeyAct, ActAfter)
}

/// The removal once "Remove" is pressed.
public struct KeyRemoval: Sendable, Equatable {
    /// Whether "I ran it" is on its way.
    public let sending: Bool
}

/// The set-up of this Mac's key, and the telling of the service when the
/// owner took a key out of the anchor.
@MainActor @Observable public final class KeySetUp {
    /// Where the set-up is.
    public private(set) var step: KeySetUpStep = .notStarted
    /// Why it stopped short, if it did.
    public private(set) var problem: KeySetUpProblem?
    /// The key being set up, as the port gave it. Its id is the one shown:
    /// the service's must match it.
    public private(set) var key: MadeKey?
    /// Whether the owner pressed "Remove", so the page says how a key leaves
    /// the anchor and offers "I ran it".
    public private(set) var removalShown = false
    /// The keys this Mac holds, as the port said when last asked.
    public private(set) var held: [String] = []
    /// The service's try for the key, while one is open.
    @ObservationIgnored private var enrolment: Enrolment?
    /// Counts the moves that can add a key, so a read of the keys sent
    /// before one began never makes the app forget a key.
    @ObservationIgnored private var moves = 0

    /// Offering the public half.
    public let offer: ActControl<KeyOfferParams, KeyOfferReturns>
    /// Taking the key into use with its signature.
    public let enroll: ActControl<KeyEnrollParams, KeyEnrollReturns>
    /// Telling the service the anchor changed.
    public let took: ActControl<KeyTookParams, KeyTookReturns>

    @ObservationIgnored private let runner: ActRunner
    @ObservationIgnored private let loader: ReadLoader

    /// The set-up on the source whose act runner and reads these are.
    public init(acts: ActRunner, loader: ReadLoader) {
        runner = acts
        self.loader = loader
        offer = acts.control(for: Calls.keyOffer)
        enroll = acts.control(for: Calls.keyEnroll)
        took = acts.control(for: Calls.keyTook)
    }

    /// The first move, on "Set up" or "Set up a new key": the Mac makes a key
    /// and offers its public half. A key made for this set-up whose offer
    /// did not go is offered again, rather than a second one made.
    public func start() async {
        guard step == .notStarted || step == .enrolled else { return }
        if step == .enrolled {
            key = nil
        }
        moves += 1
        problem = nil
        step = .making
        guard let made = await madeKey() else {
            step = .notStarted
            return
        }
        key = made
        await offer.press(KeyOfferParams(publicKey: Data(made.publicKey).base64EncodedString()))
        await tookOffer(made, else: .notStarted)
    }

    /// The third move, on "Next": one touch signs the service's text with
    /// the new key, and the signature goes with `key.enroll`. A try that ran
    /// out, or that the service let go, is offered anew first.
    public func tryKey() async {
        guard step == .offered, let made = key else { return }
        moves += 1
        problem = nil
        step = .trying
        let now = runner.clock.now()
        if enrolment.map({ $0.expiresAt.date <= now }) ?? true {
            enrolment = nil
            await offer.press(
                KeyOfferParams(publicKey: Data(made.publicKey).base64EncodedString()))
            await tookOffer(made, else: .offered)
            guard step == .offered, enrolment != nil else { return }
            step = .trying
        }
        guard let open = enrolment, let signature = await signature(of: open, with: made) else {
            step = .offered
            return
        }
        await enroll.press(KeyEnrollParams(enrolment: open.id, signature: signature))
        await tookEnrolment()
    }

    /// "I ran it", once the owner took a key out of the anchor: the service
    /// reads the anchor again, and the app forgets each key it no longer
    /// lists.
    public func ranRemoval() async {
        await took.press(KeyTookParams())
        await tookRemoval()
    }

    /// "Remove": the page says how the key leaves the anchor.
    public func showRemoval() {
        removalShown = true
    }

    /// "Try again" under a refused act: a new press of the move that sent
    /// it.
    public func pressAgain(_ act: KeyAct) async {
        switch act {
        case .offer where step == .offered, .enroll: await tryKey()
        case .offer: await start()
        case .took: await ranRemoval()
        }
    }

    /// "Try again" under an act with no answer: the same act goes again, with
    /// the same request id, and its answer is taken as the first send's
    /// would have been.
    public func tryAgain(_ act: KeyAct) async {
        switch act {
        case .offer:
            guard let made = key, step == .notStarted || step == .offered else { return }
            moves += 1
            let before = step
            step = before == .offered ? .trying : .making
            await offer.tryAgain()
            await tookOffer(made, else: before)
        case .enroll:
            guard step == .offered else { return }
            moves += 1
            step = .trying
            await enroll.tryAgain()
            await tookEnrolment()
        case .took:
            await took.tryAgain()
            await tookRemoval()
        }
    }

    /// "See what was saved" under an act with no answer: the act is
    /// forgotten, and its move can be pressed again.
    public func seeWhatWasSaved(_ act: KeyAct) {
        switch act {
        case .offer: offer.seeWhatWasSaved()
        case .enroll: enroll.seeWhatWasSaved()
        case .took: took.seeWhatWasSaved()
        }
    }

    /// The page opened: the keys and the notices are read, and once the
    /// keys are in, the app forgets each key it holds that the service no
    /// longer lists, unless a set-up began meanwhile.
    public func pageOpened() async {
        let before = moves
        async let notices: Void = loader.open(Calls.noticeList, NoticeListParams())
        await loader.open(Calls.keyList, KeyListParams())
        if moves == before, step != .making, step != .trying,
            let listed = runner.client.store.enrolledKeys
        {
            await forgetKeys(notIn: listed)
        }
        await notices
    }

    /// The page closed: its reads are let go.
    public func pageClosed() {
        loader.close(Calls.keyList, KeyListParams())
        loader.close(Calls.noticeList, NoticeListParams())
    }

    /// What the page draws of the set-up, as plain values.
    public var facts: KeySetUpFacts {
        KeySetUpFacts(
            step: step, newKey: step == .offered || step == .trying ? key : nil,
            held: held,
            removal: removalShown || took.state == .sending
                ? KeyRemoval(sending: took.state == .sending) : nil,
            problem: lastProblem)
    }

    /// The set-up's own reason first; otherwise the lines of the last act
    /// that did not go through. The enrolment's three refusals are the
    /// set-up's own.
    private var lastProblem: KeyProblem? {
        if let problem { return .setUp(problem) }
        let acts: [(KeyAct, ActState, Bool)] = [
            (.took, took.state, took.canTryAgain),
            (.enroll, enroll.state, enroll.canTryAgain),
            (.offer, offer.state, offer.canTryAgain),
        ]
        for (act, state, canTryAgain) in acts {
            if let after = actAfter(state, canTryAgain: canTryAgain, proofNotPossible: false) {
                return .act(act, after)
            }
        }
        return nil
    }

    /// A new key from the port, or the one already made for this set-up.
    private func madeKey() async -> MadeKey? {
        if let key { return key }
        switch await runner.signer.makeKey() {
        case .made(let made):
            return made
        case .twoHeld:
            problem = .twoKeysHeld
        case .notPossible:
            problem = .cannotMakeKey
        }
        return nil
    }

    /// Takes the offer's answer and keeps the try: the step is then
    /// `offered`, or `otherwise` when no try came. A try for another key
    /// stops the set-up, and the key made for it is forgotten.
    private func tookOffer(_ made: MadeKey, else otherwise: KeySetUpStep) async {
        if let answer = offer.result?.enrolment, answer.key != made.id {
            runner.logFault(Calls.keyOffer.row, reason: "enrolment_for_another_key")
            problem = .otherKey
            key = nil
            enrolment = nil
            step = .notStarted
            await runner.signer.forget(key: made.id)
        } else if let answer = offer.result?.enrolment {
            enrolment = answer
            step = .offered
        } else {
            step = otherwise
        }
        held = await runner.signer.heldKeys()
    }

    /// The owner's touch, then the signature over the try's text exactly as
    /// the service wrote it, in base64. Nil when no signature was made.
    private func signature(of open: Enrolment, with made: MadeKey) async -> String? {
        let reason = reasonLine(
            nil, otherwise: SignedConfirmationWords.tryReason, source: runner.client.role)
        await runner.finger?.promptGoesUp()
        defer { runner.finger?.promptEnded() }
        switch await runner.signer.sign(Array(open.sign.utf8), withKey: made.id, reason: reason) {
        case .signed(let signature):
            return Data(signature).base64EncodedString()
        case .cancelled:
            return nil
        case .keyNotHeld, .notPossible:
            problem = .cannotSign
            return nil
        }
    }

    /// Takes the enrolment's answer: the key into the store's enrolled keys,
    /// then the keys read again; or the refusal, as the page draws it, with
    /// the key still offered.
    private func tookEnrolment() async {
        if let result = enroll.result {
            runner.client.store.applyRead(result)
            enrolment = nil
            step = .enrolled
            held = await runner.signer.heldKeys()
            await loader.tryAgain(Calls.keyList, KeyListParams())
            return
        }
        step = .offered
        held = await runner.signer.heldKeys()
        guard case .refused(let refusal) = enroll.state, let refused = refusal.refusal else {
            return
        }
        switch refused.reason {
        case "not_anchored":
            problem = .notAnchored(refused.message)
        case "proof_refused":
            enrolment = nil
            problem = .proofRefused(refused.message)
        case "challenge_gone":
            enrolment = nil
            problem = .tryGone(refused.message)
        default:
            break
        }
    }

    /// Takes the answer to "I ran it": the keys the service now lists, and
    /// each key it no longer lists forgotten.
    private func tookRemoval() async {
        guard let result = took.result else { return }
        removalShown = false
        runner.client.store.applyRead(result)
        await forgetKeys(notIn: result.keys)
    }

    /// Forgets each key this Mac holds that the service no longer lists, but
    /// never the one being set up, and only for the owner's own service: a
    /// trial copy's answer never makes the app forget a key. A key whose
    /// offer did not go is still being set up: the next press offers it.
    private func forgetKeys(notIn listed: [SigningKey]) async {
        guard runner.client.role == .service else { return }
        let settingUp = step != .enrolled ? key.map { [$0.id] } ?? [] : []
        let kept = Set(listed.map(\.id)).union(settingUp)
        for key in await runner.signer.heldKeys() where !kept.contains(key) {
            await runner.signer.forget(key: key)
        }
        held = await runner.signer.heldKeys()
    }
}
