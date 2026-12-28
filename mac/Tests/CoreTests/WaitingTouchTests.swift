// A card that waits for the owner's finger: the touch is the yes to the
// question as it was drawn, with the proof in it, and to nothing else.

import Core
import Foundation
import LinkRecords
import Ports
import TestKit
import Testing

private let strong: [String: Json] = [
    "level": .string("strong"), "sign": .string("made-up yes"),
    // A minute after the rig's clock starts.
    "expires_at": .string("2026-12-09T22:16:04Z"),
]

private func question(_ id: String = "made-up-question", shown: String = "made-up-hash")
    -> Question
{
    MadeUp.question(
        id, session: "made-up-session",
        with: strong.merging(["shown": .string(shown)]) { $1 })
}

private let ask = ProofAsk(pick: .presence, signing: "made-up yes", reason: "Push")

@MainActor private final class OneFlag {
    var isUp = false
}

/// A card on a Mac whose finger the test plays.
@MainActor private final class WaitRig {
    let finger: ScriptedFinger
    let rig: ActRig
    let card: QuestionCard
    var isInSight = true

    init(
        finger: ScriptedFinger = ScriptedFinger(), presence: ScriptedPresence = .init(),
        _ asked: Question = question()
    ) {
        self.finger = finger
        rig = ActRig(presence: presence, finger: finger)
        card = rig.card(asked)
    }

    /// The card is armed and has the turn, as its view would see to it.
    func takeTheTurn() async {
        await card.finger?.look()
        await rig.arm(card)
        card.finger?.isReady(card.question)
    }

    /// A wait of the card's, begun.
    func wait(_ ask: ProofAsk = ask) async -> Task<Void, Never> {
        let before = await finger.waits
        let task = Task { await card.waitForTouch(proving: ask, .yes) { self.isInSight } }
        while await finger.waits == before, !Task.isCancelled { await Task.yield() }
        return task
    }

    /// Returns once the wait ended, or its answer left the app, which no test
    /// that calls this wants: such an answer would wait for ever.
    func settle(_ wait: Task<Void, Never>) async {
        let ended = OneFlag()
        Task {
            await wait.value
            ended.isUp = true
        }
        while !ended.isUp, card.answer?.state == .ready, !Task.isCancelled { await Task.yield() }
    }
}

@MainActor @Test(.timeLimit(.minutes(1))) func aTouchIsTheYesWithItsProof() async {
    let keys = Set(["made-up-key"])
    let signed = Data(Array("made-up-key:made-up yes".utf8)).base64EncodedString()
    let proofs: [(ProofPick, Json)] = [
        (.presence, .object(["kind": .string("presence"), "by": .string("touch_id")])),
        (
            .signature(key: "made-up-key"),
            .object([
                "kind": .string("signature"), "key": .string("made-up-key"),
                "signature": .string(signed),
            ])
        ),
    ]
    for (pick, proof) in proofs {
        let made = WaitRig(finger: ScriptedFinger(keys: keys))
        let farEnd = await made.rig.link.connect()
        await made.takeTheTurn()
        #expect(made.card.waitsForFinger(pick))
        let wait = await made.wait(
            ProofAsk(pick: pick, signing: "made-up yes", reason: "Push"))
        await made.finger.touch()
        let sent = await sentCall(farEnd)
        // The view ends its task as the answer leaves. The answer still counts.
        wait.cancel()
        await farEnd.write(
            resultLine(callNumber(sent), QuestionAnswerReturns(question: question(), atPos: 2)))
        await wait.value
        #expect(made.card.answer?.state == .done)
        guard case .object(let params) = sent["params"] else {
            Issue.record("no params")
            return
        }
        #expect(sent["method"] == .string("question.answer"))
        #expect(params["question"] == .string("made-up-question"))
        #expect(params["answer"] == .string("yes"))
        #expect(params["shown"] == .string("made-up-hash"))
        #expect(params["proof"] == proof)
        // A second touch, meant for this card, is no yes to the next.
        #expect(made.card.finger?.holder == nil)
    }
}

@MainActor @Test(.timeLimit(.minutes(1))) func aCardThatTakesNoYesWaitsForNoFinger() async {
    let made = WaitRig()
    await made.card.finger?.look()
    made.card.finger?.isReady(made.card.question)
    await made.card.waitForTouch(proving: ask, .yes) { true }
    #expect(await made.finger.waits == 0, "Not armed")
    await made.rig.arm(made.card)
    await made.card.waitForTouch(proving: ask, .yes) { false }
    #expect(await made.finger.waits == 0, "Not all in sight")
}

@MainActor @Test(.timeLimit(.minutes(1))) func aTouchAfterTheCardChangedSaysNothing() async {
    let changes: [(String, @MainActor (WaitRig) -> Void)] = [
        ("out of sight", { $0.isInSight = false }),
        ("moved", { $0.card.armed.moved() }),
        ("behind", { $0.card.armed.windowWentBehind() }),
        (
            "another text",
            {
                $0.card.update(question(shown: "another-hash"))
            }
        ),
        (
            "out of time",
            { made in
                made.rig.clock.advance(by: 61)
            }
        ),
        ("not open", { _ = $0.rig.link.store.applySnapshot(MadeUp.snapshot(head: 2)) }),
    ]
    for (name, change) in changes {
        let made = WaitRig()
        let farEnd = await made.rig.link.connect()
        await made.takeTheTurn()
        let wait = await made.wait()
        change(made)
        await made.finger.touch()
        await made.settle(wait)
        #expect(made.card.answer?.state == .ready, "\(name)")
        #expect(await made.rig.link.nextIsOnlyARead(farEnd), "\(name)")
    }
}

@MainActor @Test(.timeLimit(.minutes(1))) func aWaitThatIsTakenBackDropsTheTouch() async {
    let made = WaitRig()
    let farEnd = await made.rig.link.connect()
    await made.takeTheTurn()
    let wait = await made.wait()
    wait.cancel()
    await made.finger.touch()
    await made.settle(wait)
    #expect(made.card.answer?.state == .ready)
    #expect(await made.rig.link.nextIsOnlyARead(farEnd))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aWaitMacOSEndedNeedsAClickBeforeTheNext() async {
    let made = WaitRig()
    await made.takeTheTurn()
    let wait = await made.wait()
    let turn = made.card.finger
    let other = question("another-question")
    turn?.isReady(other)
    // As after a finger that was not read. The owner tries again at once.
    await made.finger.end(.cancelled)
    await wait.value
    #expect(turn?.holder == nil, "The next try could say yes to another card")
    #expect(turn?.isPossible == true)
    turn?.clicked(made.card.question.id)
    #expect(turn?.holder == made.card.question.id)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aTouchAfterAClickOnAnotherCardIsDropped() async {
    let made = WaitRig()
    let farEnd = await made.rig.link.connect()
    await made.takeTheTurn()
    let wait = await made.wait()
    let other = question("another-question")
    made.card.finger?.isReady(other)
    made.card.finger?.clicked(other.id)
    await made.finger.touch()
    await made.settle(wait)
    #expect(made.card.answer?.state == .ready)
    #expect(await made.rig.link.nextIsOnlyARead(farEnd))
    #expect(made.card.finger?.holder == other.id)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aTouchThatMadeNoProofBringsTheButtonBack() async {
    let made = WaitRig()
    await made.takeTheTurn()
    let wait = await made.wait()
    await made.finger.end(.notPossible)
    await wait.value
    #expect(!made.card.waitsForFinger(.presence))
    await made.card.finger?.look()
    #expect(!made.card.waitsForFinger(.presence), "The same touch was asked for again")
}

@MainActor @Test(.timeLimit(.minutes(1))) func noCardWaitsBesideAPromptOfTheMacs() async {
    let presence = ScriptedPresence()
    let made = WaitRig(presence: presence)
    _ = await made.rig.link.connect()
    await made.takeTheTurn()
    let wait = await made.wait()
    let pressed = Task { await made.card.pressYes(proving: ask) }
    await wait.value
    while await !presence.isAsking, !Task.isCancelled { await Task.yield() }
    let turn = made.card.finger
    let other = question("another-question")
    turn?.isReady(other)
    turn?.clicked(other.id)
    #expect(turn?.holder == nil)
    await presence.answer(.cancelled)
    await pressed.value
    #expect(turn?.holder == nil, "The finger on the prompt could say yes to a card")
    turn?.clicked(other.id)
    #expect(turn?.holder == other.id)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aPromptWhoseActEndedMeanwhileIsNeverShown() async {
    let presence = ScriptedPresence(answers: [.cancelled])
    let made = WaitRig(presence: presence)
    _ = await made.rig.link.connect()
    await made.takeTheTurn()
    let wait = await made.wait()
    let pressed = Task { await made.card.pressYes(proving: ask) }
    while made.card.answer?.state != .proving, !Task.isCancelled { await Task.yield() }
    made.card.answer?.leave()
    await pressed.value
    await wait.value
    #expect(await presence.reasons == [])
}

@MainActor @Test(.timeLimit(.minutes(1))) func onlyAStrongYesThatAFingerCanProveWaits() async {
    let made = WaitRig()
    #expect(!made.card.waitsForFinger(.presence), "Before this Mac was asked")
    await made.card.finger?.look()
    #expect(made.card.waitsForFinger(.presence))
    #expect(made.card.waitsForFinger(.signature(key: "made-up-key")))
    #expect(!made.card.waitsForFinger(.needsThisMacsKey))
    #expect(!made.card.waitsForFinger(.cannotConfirmHere))
    #expect(!made.card.waitsForFinger(nil))
    let press = made.rig.card(MadeUp.question("a-press", session: "made-up-session"))
    #expect(!press.waitsForFinger(.presence))
    #expect(!ActRig().card(question()).waitsForFinger(.presence), "With no finger to wait for")
}

/// An email with a subject the owner may write, to go out for good.
private func email() -> Question {
    let subject: Json = .object([
        "name": .string("subject"),
        "value": .object([
            "text": .string("Two times"), "source": .string("model"), "unseen": .array([]),
            "cut": .bool(false),
        ]),
    ])
    let changeable: Json = .object([
        "step": .string("s1"), "accounts": .array([]),
        "arguments": .array([
            .object(["name": .string("subject"), "form": .string("text")])
        ]),
    ])
    let more: [String: Json] = [
        "outward": .bool(true), "can_undo": .bool(false), "label": .string("sent_email"),
        "action_class": .string("external_message"),
        "step": .string("s1"), "arguments": .array([subject]),
        "may_change": .array([changeable]),
    ]
    return MadeUp.question(
        "made-up-question", session: "made-up-session", with: strong.merging(more) { $1 })
}

@MainActor @Test(.timeLimit(.minutes(1)))
func aTouchThatSendsAnEmailWaitsItsFewSecondsWithUndo() async {
    for takesBack in [true, false] {
        let made = WaitRig(email())
        let farEnd = await made.rig.link.connect()
        await made.takeTheTurn()
        let wait = await made.wait()
        await made.finger.touch()
        while made.card.answer?.state != .held, !Task.isCancelled { await Task.yield() }
        let held = made.rig.runner.held
        #expect(held.all.map(\.words) == ["Your email goes out in a few seconds."])
        #expect(await made.rig.link.nextIsOnlyARead(farEnd))
        if takesBack {
            held.undo(made.card.question.id)
            await wait.value
            #expect(made.card.answer?.state == .ended(.cancelled))
        } else {
            made.rig.clock.advance(by: Limits.sendWaitsSeconds)
            let sent = await sentCall(farEnd)
            #expect(sent["method"] == .string("question.answer"))
            await farEnd.write(
                resultLine(callNumber(sent), QuestionAnswerReturns(question: email(), atPos: 2)))
            await wait.value
        }
        #expect(held.all.isEmpty)
    }
}

@MainActor @Test(.timeLimit(.minutes(1)))
func aFingerSaysNothingToACardTheOwnerWritesOn() async {
    let made = WaitRig(email())
    await made.takeTheTurn()
    #expect(made.card.waitsForFinger(.presence))
    let wait = await made.wait()
    made.card.changeWords()
    await made.finger.touch()
    await made.settle(wait)
    #expect(made.card.answer?.state == .ready)
    #expect(!made.card.waitsForFinger(.presence), "The owner presses the yes to their own words")
    made.card.cancelChanges()
    #expect(made.card.waitsForFinger(.presence))
}
