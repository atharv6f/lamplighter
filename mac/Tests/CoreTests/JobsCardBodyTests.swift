// A job's body on its question's card: the yes waits until the job's words,
// its check and its first-look script are each on the card whole, a read for
// a replaced question counts for nothing, and a text that cannot be read
// takes no yes.

import Core
import Foundation
import LinkRecords
import TestKit
import Testing
import Words

private let beforeItCloses = Date(timeIntervalSince1970: 1_796_854_504)

/// A text the question carries only the start of.
private func cutText(_ text: String) -> Json {
    .object([
        "text": .string(text), "source": .string("model"), "unseen": .array([]),
        "cut": .bool(true), "whole": .object(["id": .string("made-up-blob"), "bytes": .int(900)]),
    ])
}

/// A question that proposes a job, a minute after the rig's clock starts,
/// with the draft's fields given in place of its own.
private func proposing(
    _ draftFields: [String: Json], shown: String = "made-up-shown", arguments: [Json] = []
) -> Question {
    var fields = fieldsOf(JobsMadeUp.draft("draft_1", job: "inbox-digest", checkDrafted: true))
    fields.merge(draftFields) { _, given in given }
    return MadeUp.question(
        "made-up-question", session: "made-up-session",
        with: [
            "expires_at": .string("2026-12-09T22:16:04Z"), "level": .string("press"),
            "proposes_job": .object(fields), "shown": .string(shown),
            "arguments": .array(arguments),
        ])
}

/// A record's fields as the service writes them.
private func fieldsOf(_ record: some Encodable) -> [String: Json] {
    guard let data = try? JSONEncoder().encode(record),
        case .object(let fields)? = try? JSONDecoder().decode(Json.self, from: data)
    else { preconditionFailure("A record is written as an object") }
    return fields
}

private let wholeCheck = MarkedText(
    text: "made-up check, its start and its end", source: .model, unseen: [], cut: false)

@MainActor @Test(.timeLimit(.minutes(1))) func aJobsCardEnablesYesOnlyWhenItsCheckIsReadWhole()
    async
{
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let question = proposing(["check_text": cutText("made-up check, its start")])
    let body = JobsCardBody(question: question, client: rig.link.client)
    let card = rig.card(question, parts: [.job: body])
    await rig.arm(card)
    #expect(!body.isWhole)
    #expect(card.controls(.yes, pick: nil, now: beforeItCloses).yes == .notWhole)
    async let shown: Void = body.showWhole(.check)
    let read = await sentCall(farEnd)
    #expect(read["method"] == .string("record.blob"))
    #expect(body.reading == .check)
    await farEnd.write(
        resultLine(callNumber(read), RecordBlobReturns(text: wholeCheck, atPos: 1)))
    await shown
    #expect(body.reading == nil)
    #expect(body.text(.check) == wholeCheck)
    #expect(body.isWhole)
    #expect(card.controls(.yes, pick: nil, now: beforeItCloses).yes == .enabled)
    // A check read whole for one record says nothing of the next one's.
    let newer = proposing(
        ["check_text": cutText("made-up other check")], shown: "made-up-new-shown")
    card.update(newer)
    #expect(body.text(.check) == newer.proposesJob?.checkText)
    #expect(!body.isWhole)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aJobsCutWordsAreDrawnWholeOnItsLinesOnceRead()
    async
{
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    var job = fieldsOf(JobsMadeUp.job("inbox-digest"))
    job["brief"] = cutText("Sum up the made-up inbox")
    let body = JobsCardBody(question: proposing(["job": .object(job)]), client: rig.link.client)
    #expect(!body.isWhole)
    let whole = MarkedText(
        text: "Sum up the made-up inbox every morning", source: .model, unseen: [], cut: false)
    async let shown: Void = body.showWhole(.brief)
    let read = await sentCall(farEnd)
    await farEnd.write(resultLine(callNumber(read), RecordBlobReturns(text: whole, atPos: 1)))
    await shown
    #expect(body.isWhole)
    let does = body.lines(zone: DrawingZone(ownerZone: nil, orThisMacs: "UTC")).first
    #expect(does?.value == .marked(whole))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aReadForAReplacedJobQuestionCountsForNothing()
    async
{
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let question = proposing(["check_text": cutText("made-up check, its start")])
    let body = JobsCardBody(question: question, client: rig.link.client)
    let card = rig.card(question, parts: [.job: body])
    async let shown: Void = body.showWhole(.check)
    let read = await sentCall(farEnd)
    let newer = proposing(
        ["check_text": cutText("made-up other check")], shown: "made-up-new-shown")
    card.update(newer)
    await farEnd.write(
        resultLine(callNumber(read), RecordBlobReturns(text: wholeCheck, atPos: 1)))
    await shown
    #expect(body.text(.check) == newer.proposesJob?.checkText)
    #expect(!body.isWhole)
    await rig.arm(card)
    #expect(card.controls(.yes, pick: nil, now: beforeItCloses).yes == .notWhole)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aJobWhoseScriptCannotBeReadTakesNoYes() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let question = proposing(["first_look_script": cutText("made-up script, its start")])
    let body = JobsCardBody(question: question, client: rig.link.client)
    let card = rig.card(question, parts: [.job: body])
    await rig.arm(card)
    async let shown: Void = body.showWhole(.firstLook)
    let read = await sentCall(farEnd)
    await farEnd.write(refusalLine(callNumber(read), kind: "invalid_input", reason: "no_such"))
    await shown
    #expect(body.cannotReadWhole)
    #expect(card.controls(.yes, pick: nil, now: beforeItCloses).yes == .cannotReadWhole)
    // A new record is drawn from its start and may be read again, so the
    // failed read no longer refuses the yes.
    card.update(
        proposing(
            ["first_look_script": cutText("made-up script, its start")],
            shown: "made-up-new-shown"))
    #expect(!body.cannotReadWhole)
    await rig.arm(card)
    #expect(card.controls(.yes, pick: nil, now: beforeItCloses).yes == .notWhole)
}

@MainActor @Test func aJobThatCameWholeTakesAYesAtOnce() async {
    let rig = ActRig()
    let question = proposing([:])
    let body = JobsCardBody(question: question, client: rig.link.client)
    let card = rig.card(question, parts: [.job: body])
    await rig.arm(card)
    #expect(body.isWhole)
    #expect(card.fieldsNotShown.isEmpty)
    #expect(card.controls(.yes, pick: nil, now: beforeItCloses).yes == .enabled)
}

/// An argument of the call that proposes the job.
private func argument(_ name: String, _ value: Json) -> Json {
    .object(["name": .string(name), "value": value])
}

private func text(_ words: String) -> Json {
    .object([
        "text": .string(words), "source": .string("model"), "unseen": .array([]),
        "cut": .bool(false),
    ])
}

@MainActor @Test func aProposedJobIsNamedInItsHeadingAndSaidOnceByItsCard() async {
    // The job's lines say what the call gives, so the card lists only what
    // they leave out: a limit of the job's own. The call's brief is cut here,
    // and the yes needs only the brief the card draws.
    let rig = ActRig()
    var job = fieldsOf(
        JobsMadeUp.draft("draft_1", job: "inbox-digest", checkDrafted: true).job)
    job["connector_tools"] = .array([.string("gmail__search_threads")])
    let question = proposing(
        ["job": .object(job)],
        arguments: [
            argument("accounts", text("[\"gmail\"]")),
            argument("brief", cutText("Sum up the made-up inbox")),
            argument("id", text("inbox-digest")), argument("max_dollars", text("2")),
            argument("outside", text("true")), argument("private", text("false")),
            argument("times", text("[\"14:15\"]")),
        ])
    let body = JobsCardBody(question: question, client: rig.link.client)
    let card = rig.card(question, parts: [.job: body])
    #expect(card.named.map(\.argument.name) == ["max_dollars"])
    // The account is not listed because the job's lines name it.
    let lines = body.lines(zone: DrawingZone(ownerZone: nil, orThisMacs: "UTC"))
    #expect(lines.contains { $0.name.text == "May use" })
    #expect(
        question.heading
            == .setsUp(
                JobsLine([
                    .words("Set up the job "), .record(RecordText("inbox-digest")), .words("?"),
                ])))
    _ = await rig.link.connect()
    await rig.arm(card)
    #expect(card.controls(.yes, pick: nil, now: beforeItCloses).yes == .enabled)
    // With no part to draw the job, the card lists all the call gives.
    #expect(rig.card(question).named.count == 7)
}
