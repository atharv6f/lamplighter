// A push's body on its card: the yes waits until the whole change is on the
// card, a read for a replaced question counts for nothing, a change that
// cannot be read takes no yes.

import Core
import Foundation
import LinkRecords
import TestKit
import Testing
import Words

private let beforeItCloses = Date(timeIntervalSince1970: 1_796_854_504)

private func cutChange(_ text: String) -> Json {
    .object([
        "text": .string(text), "source": .string("model"), "unseen": .array([]),
        "cut": .bool(true), "whole": .object(["id": .string("made-up-blob"), "bytes": .int(900)]),
    ])
}

/// A push question, a minute after the rig's clock starts, with the start
/// of its change cut.
private func push(_ fields: [String: Json] = [:]) -> Question {
    let file: Json = .object([
        "path": .string("made-up/workflow.yml"), "status": .string("modified"),
        "added": .int(3), "removed": .int(1), "bytes": .int(240),
        "can_run_code": .bool(true), "changes_how_shown": .bool(false),
    ])
    let given: [String: Json] = [
        "expires_at": .string("2026-12-09T22:16:04Z"), "level": .string("press"),
        "changed_files": .array([file]), "change": cutChange("+made-up first line\n"),
    ]
    return MadeUp.question(
        "made-up-question", session: "made-up-session",
        with: fields.merging(given) { field, _ in field })
}

private let wholeChange = MarkedText(
    text: "+made-up first line\n+made-up last line\n", source: .model, unseen: [], cut: false)

@MainActor @Test(.timeLimit(.minutes(1))) func pushCardEnablesYesOnlyWhenTheWholeChangeIsOnIt()
    async
{
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let body = QuestionsPushBody(question: push(), client: rig.link.client)
    let card = rig.card(push(), parts: [.change: body])
    await rig.arm(card)
    #expect(!body.isWhole)
    #expect(card.controls(.yes, pick: nil, now: beforeItCloses).yes == .notWhole)
    async let seen: Void = body.seeAllOfIt()
    let read = await sentCall(farEnd)
    #expect(read["method"] == .string("record.blob"))
    await farEnd.write(
        resultLine(callNumber(read), RecordBlobReturns(text: wholeChange, atPos: 1)))
    await seen
    #expect(body.change == wholeChange)
    #expect(body.isWhole)
    #expect(card.controls(.yes, pick: nil, now: beforeItCloses).yes == .enabled)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aReadForAReplacedPushQuestionCountsForNothing()
    async
{
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let body = QuestionsPushBody(question: push(), client: rig.link.client)
    let card = rig.card(push(), parts: [.change: body])
    async let seen: Void = body.seeAllOfIt()
    let read = await sentCall(farEnd)
    let newer = push([
        "shown": .string("made-up-new-hash"), "change": cutChange("+made-up other line\n"),
    ])
    card.update(newer)
    await farEnd.write(
        resultLine(callNumber(read), RecordBlobReturns(text: wholeChange, atPos: 1)))
    await seen
    #expect(body.change == newer.change)
    #expect(!body.isWhole)
    await rig.arm(card)
    #expect(card.controls(.yes, pick: nil, now: beforeItCloses).yes == .notWhole)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aPushWhoseChangeCannotBeReadTakesNoYes() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let body = QuestionsPushBody(question: push(), client: rig.link.client)
    let card = rig.card(push(), parts: [.change: body])
    await rig.arm(card)
    async let seen: Void = body.seeAllOfIt()
    let read = await sentCall(farEnd)
    await farEnd.write(refusalLine(callNumber(read), kind: "invalid_input", reason: "no_such"))
    await seen
    #expect(body.cannotReadWhole)
    #expect(card.controls(.yes, pick: nil, now: beforeItCloses).yes == .cannotReadWhole)
    // A new record is drawn from its start, and may be read again, so the
    // failed read no longer refuses the yes.
    card.update(push(["shown": .string("made-up-new-hash")]))
    #expect(!body.cannotReadWhole)
    await rig.arm(card)
    #expect(card.controls(.yes, pick: nil, now: beforeItCloses).yes == .notWhole)
}
