// A yes that can't be taken back waits a few seconds with Undo in view before
// it is sent. Undo, sleep, a lost link, a closed window and a changed question
// each keep it from being sent, and all but the Undo say so.

import Core
import Foundation
import LinkRecords
import TestKit
import Testing

private let email: [String: Json] = [
    "level": .string("strong"), "outward": .bool(true), "can_undo": .bool(false),
    "action_class": .string("external_message"), "label": .string("sent_email"),
    "expires_at": .string("2026-12-09T22:16:04Z"),
]
private let asked = QuestionId(rawValue: "made-up-question")

private func emailQuestion(_ fields: [String: Json] = [:]) -> Question {
    MadeUp.question(
        "made-up-question", session: "made-up-session",
        with: email.merging(fields) { _, given in given })
}

/// An armed card with an answer to an email on its way.
@MainActor private final class Waiting {
    let rig = ActRig(presence: ScriptedPresence(answers: [.confirmedByTouchID]))
    let farEnd: PipeFarEnd
    let card: QuestionCard
    let pressed: Task<Void, Never>
    var held: HeldSends { rig.runner.held }

    init(
        _ question: Question = emailQuestion(),
        press: @escaping @MainActor (QuestionCard) async -> Void = {
            await $0.pressYes(pick: .presence)
        }
    ) async {
        let rig = rig
        farEnd = await rig.link.connect()
        let card = rig.card(question)
        self.card = card
        await rig.arm(card)
        pressed = Task {
            await press(card)
        }
        // The act's own watch for the question's time, and the few seconds.
        while rig.clock.waitCount < 2, !Task.isCancelled { await Task.yield() }
    }

    func passes(_ seconds: Double) {
        rig.clock.advance(by: seconds)
    }
}

@MainActor @Test(.timeLimit(.minutes(1))) func aYesToAnEmailIsSentOnlyAfterItsFewSeconds() async {
    let waiting = await Waiting()
    #expect(waiting.held.all.map(\.words) == ["Sending"])
    #expect(waiting.card.answer?.state == .held)
    #expect(await waiting.rig.link.nextIsOnlyARead(waiting.farEnd))
    waiting.passes(Limits.sendWaitsSeconds)
    let sent = await sentCall(waiting.farEnd)
    #expect(sent["method"] == .string("question.answer"))
    #expect(!waiting.held.all.isEmpty, "the line stays until the answer comes")
    await waiting.farEnd.write(
        resultLine(callNumber(sent), QuestionAnswerReturns(question: emailQuestion(), atPos: 2)))
    await waiting.pressed.value
    #expect(waiting.card.answer?.state == .done)
    #expect(waiting.held.all.isEmpty)
}

@MainActor @Test(.timeLimit(.minutes(1))) func undoKeepsItFromBeingSentAndTheQuestionStays() async {
    let waiting = await Waiting()
    waiting.held.undo(asked)
    await waiting.pressed.value
    #expect(waiting.card.answer?.state == .ended(.cancelled))
    #expect(waiting.held.all.isEmpty, "the owner knows: they pressed it")
    #expect(waiting.card.isOpen)
    waiting.passes(Limits.sendWaitsSeconds)
    #expect(await waiting.rig.link.nextIsOnlyARead(waiting.farEnd))
}

@MainActor @Test(.timeLimit(.minutes(1)))
func aMacThatSleepsAndAWindowThatClosesSendNothingAndSaySo() async {
    for stop in ["sleep", "window"] {
        let waiting = await Waiting()
        if stop == "sleep" {
            waiting.rig.runner.macWillSleep()
        } else {
            waiting.held.stopAll()
        }
        await waiting.pressed.value
        #expect(waiting.held.all.map(\.notSent) == ["Not sent"], "\(stop)")
        #expect(await waiting.rig.link.nextIsOnlyARead(waiting.farEnd), "\(stop)")
        waiting.held.seen(asked)
        #expect(waiting.held.all.isEmpty)
    }
}

@MainActor @Test(.timeLimit(.minutes(1))) func aWaitThatEndsFarTooLateSendsNothing() async {
    let waiting = await Waiting()
    // The app was held up: the few seconds ended long after the press.
    waiting.passes(Limits.sendTooLateSeconds + 1)
    await waiting.pressed.value
    #expect(waiting.held.all.map(\.notSent) == ["Not sent"])
    #expect(await waiting.rig.link.nextIsOnlyARead(waiting.farEnd))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aLinkThatDropsWhileItWaitsSendsNothing() async {
    let waiting = await Waiting()
    // The watcher says so as the link drops.
    waiting.rig.sendSwitch.mayBeSent = false
    while waiting.card.answer?.state == .held, !Task.isCancelled { await Task.yield() }
    #expect(waiting.card.answer?.state == .ended(.linkDropped))
    waiting.passes(Limits.sendWaitsSeconds)
    await waiting.pressed.value
    #expect(waiting.card.answer?.state == .ended(.linkDropped), "why it ended stays")
    #expect(waiting.held.all.map(\.notSent) == ["Not sent"])
}

@MainActor @Test(.timeLimit(.minutes(1))) func aQuestionThatChangesWhileItWaitsSendsNothing() async
{
    let waiting = await Waiting()
    waiting.card.update(emailQuestion(["shown": .string("made-up-new-hash")]))
    #expect(waiting.card.answer?.state == .ended(.recordChanged))
    waiting.passes(Limits.sendWaitsSeconds)
    await waiting.pressed.value
    #expect(
        waiting.held.all.map(\.notSent) == [
            "Not sent. The request changed."
        ])
    #expect(await waiting.rig.link.nextIsOnlyARead(waiting.farEnd))
}

@MainActor @Test(.timeLimit(.minutes(1)))
func aYesToAQuestionAnsweredElsewhereDoesNotSayNothingWentOut() async {
    let waiting = await Waiting()
    waiting.passes(Limits.sendWaitsSeconds)
    let sent = await sentCall(waiting.farEnd)
    await waiting.farEnd.write(refusalLine(callNumber(sent), kind: "conflict", reason: "not_open"))
    await waiting.pressed.value
    #expect(
        waiting.held.all.map(\.notSent) == [
            "Not sent. The request changed."
        ])
}

@MainActor @Test(.timeLimit(.minutes(1))) func aYesWithNoAnswerSaysItMayHaveGone() async {
    let waiting = await Waiting()
    waiting.passes(Limits.sendWaitsSeconds)
    _ = await sentCall(waiting.farEnd)
    await waiting.farEnd.close()
    await waiting.pressed.value
    #expect(
        waiting.held.all.map(\.notSent) == ["No answer came. It may have been sent."])
}

@MainActor @Test(.timeLimit(.minutes(1))) func aYesThatStaysHereOrHasAnUndoDoesNotWait() async {
    for fields: [String: Json] in [["outward": .bool(false)], ["can_undo": .bool(true)]] {
        let rig = ActRig(presence: ScriptedPresence(answers: [.confirmedByTouchID]))
        let farEnd = await rig.link.connect()
        let card = rig.card(emailQuestion(fields))
        await rig.arm(card)
        async let pressed: Void = card.pressYes(pick: .presence)
        let sent = await sentCall(farEnd)
        #expect(sent["method"] == .string("question.answer"))
        #expect(rig.runner.held.all.isEmpty)
        await farEnd.write(
            resultLine(callNumber(sent), QuestionAnswerReturns(question: emailQuestion(), atPos: 2))
        )
        await pressed
    }
}

@MainActor @Test(.timeLimit(.minutes(1))) func aYesThatWaitsCountsAsUnsentWork() async {
    let waiting = await Waiting()
    #expect(waiting.rig.runner.holdsUnsent)
    waiting.held.undo(asked)
    await waiting.pressed.value
    #expect(!waiting.rig.runner.holdsUnsent)
}

private let toMira: [String: Json] = [
    "level": .string("press"), "seen_by_others": .bool(true),
    "arguments": .array([
        .object([
            "name": .string("to"),
            "value": .object([
                "text": .string(#"["mira@example.org"]"#), "source": .string("model"),
                "unseen": .array([]), "cut": .bool(false),
            ]),
        ])
    ]),
]

@MainActor @Test(.timeLimit(.minutes(1))) func aYesThatTakesOnlyAPressWaitsTooAndSaysWhoGetsIt()
    async
{
    let waiting = await Waiting(emailQuestion(toMira)) { await $0.pressYes(pick: nil) }
    #expect(waiting.held.all.map(\.words) == ["Sending"])
    #expect(waiting.held.all.first?.to?.text == "mira@example.org")
    #expect(waiting.card.isHeld)
    #expect(await waiting.rig.presence.reasons.isEmpty)
    #expect(await waiting.rig.link.nextIsOnlyARead(waiting.farEnd))
    waiting.passes(Limits.sendWaitsSeconds)
    let sent = await sentCall(waiting.farEnd)
    await waiting.farEnd.write(
        resultLine(callNumber(sent), QuestionAnswerReturns(question: emailQuestion(), atPos: 2)))
    await waiting.pressed.value
    #expect(waiting.card.answer?.state == .done)
    #expect(waiting.held.all.isEmpty)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aNoToAnEmailCanBeTakenBack() async {
    let waiting = await Waiting(emailQuestion(toMira)) { await $0.pressNo() }
    #expect(waiting.held.all.map(\.words) == ["Not sent"])
    waiting.held.undo(asked)
    await waiting.pressed.value
    #expect(waiting.card.isOpen && !waiting.card.isHeld)
    #expect(waiting.held.all.isEmpty)
    #expect(await waiting.rig.link.nextIsOnlyARead(waiting.farEnd))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aNoThatWaitedIsGiven() async {
    let waiting = await Waiting(emailQuestion(toMira)) { await $0.pressNo() }
    waiting.passes(Limits.sendWaitsSeconds)
    let sent = await sentCall(waiting.farEnd)
    guard case .object(let params) = sent["params"] else {
        Issue.record("no params")
        return
    }
    #expect(params["answer"] == .string("no"))
    await waiting.farEnd.close()
    await waiting.pressed.value
    // The card says what came of it, and a no sent nothing.
    #expect(waiting.held.all.isEmpty)
}
