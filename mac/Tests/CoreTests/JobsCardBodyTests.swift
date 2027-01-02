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
    async let shown: Void = body.readWholes()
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

@MainActor @Test(.timeLimit(.minutes(1))) func aJobsCutWordsAreDrawnWholeOnceRead()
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
    async let shown: Void = body.readWholes()
    let read = await sentCall(farEnd)
    await farEnd.write(resultLine(callNumber(read), RecordBlobReturns(text: whole, atPos: 1)))
    await shown
    #expect(body.isWhole)
    let card = body.card(zone: DrawingZone(ownerZone: nil, orThisMacs: "UTC"))
    #expect(card?.lead == whole)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aReadForAReplacedJobQuestionCountsForNothing()
    async
{
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let question = proposing(["check_text": cutText("made-up check, its start")])
    let body = JobsCardBody(question: question, client: rig.link.client)
    let card = rig.card(question, parts: [.job: body])
    async let shown: Void = body.readWholes()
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
    async let shown: Void = body.readWholes()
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
            argument("outside", text("true")), argument("kept_here", text("false")),
            // An older question's name for it.
            argument("private", text("false")),
            argument("times", text("[\"14:15\"]")), argument("name", text("Inbox digest")),
        ])
    let body = JobsCardBody(question: question, client: rig.link.client)
    let card = rig.card(question, parts: [.job: body])
    #expect(card.named(in: card.changes[0]).map(\.argument.name) == ["max_dollars"])
    // The account is not listed because the job's lines name it.
    let made = body.card(zone: DrawingZone(ownerZone: nil, orThisMacs: "UTC"))
    #expect(made?.lines.contains { $0.name.text == "May use" } == true)
    #expect(
        body.reaches(accounts: []).map { jobsLineText($0) }
            == "It'll read Gmail, files on this Mac and the web, and only write to you."
            + " It can change files and run commands in the work folder without asking.")
    #expect(
        question.heading
            == .setsUp(
                JobsLine([
                    .words("Create the job "), .record(RecordText("Inbox digest")), .words("?"),
                ])))
    _ = await rig.link.connect()
    await rig.arm(card)
    #expect(card.controls(.yes, pick: nil, now: beforeItCloses).yes == .enabled)
    // With no part to draw the job, the card lists all the call gives.
    let bare = rig.card(question)
    #expect(bare.named(in: bare.changes[0]).count == 9)
}

/// A question that changes the made-up job from what `before` gives to what
/// `after` gives.
private func changing(
    _ changed: [String], from before: [String: Json], to after: [String: Json],
    arguments: [Json] = []
) -> Question {
    let job = fieldsOf(JobsMadeUp.draft("draft_1", job: "inbox-digest", checkDrafted: false).job)
    return proposing(
        [
            "job": .object(job.merging(after) { _, given in given }),
            "before": .object(job.merging(before) { _, given in given }),
            "changed": .array(changed.map(Json.string)), "check_text": .null,
        ], arguments: arguments)
}

/// Each line of a question's card, as its name and its words.
@MainActor private func linesOf(_ question: Question) -> [[String]] {
    let body = JobsCardBody(question: question, client: ActRig().link.client)
    let card = body.card(zone: DrawingZone(ownerZone: nil, orThisMacs: "UTC"))
    return (card?.lines ?? []).map { line in
        switch line.value {
        case .line(let words): [line.name.text, plain(words)]
        case .marked(let words): [line.name.text, words.text]
        }
    }
}

private func plain(_ line: JobsLine) -> String {
    line.pieces.map { piece in
        switch piece {
        case .words(let words): words.text
        case .record(let record):
            record.drawnPieces.map { piece in
                if case .shown(let characters) = piece { return characters }
                return "?"
            }
            .joined()
        }
    }
    .joined()
}

private func heading(_ question: Question) -> String? {
    guard case .setsUp(let line) = question.heading else { return nil }
    return plain(line)
}

/// The words on the button that says yes.
private func yes(_ question: Question) -> String {
    askWords(for: question).yes.text
}

@MainActor @Test func aChangedJobShowsOnlyWhatChangesAsItIsAndAsItBecomes() {
    let question = changing(
        ["brief", "times"],
        from: ["brief": text("Sum up the inbox"), "times": .array([.string("09:00")])],
        to: ["brief": text("Sum up unread mail"), "times": .array([.string("07:30")])],
        arguments: [
            argument("job", text("inbox-digest")), argument("brief", text("Sum up unread mail")),
            argument("times", text("[\"07:30\"]")),
        ])
    #expect(heading(question) == "Update the job Inbox digest?")
    #expect(yes(question) == "Update")
    let lines = linesOf(question)
    #expect(lines.map(\.first) == ["Does", "Becomes", "When", "Becomes"])
    #expect(lines[0][1] == "Sum up the inbox" && lines[1][1] == "Sum up unread mail")
    #expect(lines[2][1].contains("9:00 AM") && lines[3][1].contains("7:30 AM"))
    // The lines say all the call gives, so none of it is listed again.
    let rig = ActRig()
    let body = JobsCardBody(question: question, client: rig.link.client)
    let card = rig.card(question, parts: [.job: body])
    #expect(card.named(in: card.changes[0]).isEmpty)
}

@MainActor @Test func aRenamedJobIsAskedAboutByTheNameItHasNow() {
    let question = changing(
        ["name"], from: ["name": .string("Mail digest")], to: ["name": .string("Morning mail")])
    #expect(heading(question) == "Update the job Mail digest?")
}

@MainActor @Test func aChangeOfAccountsNamesEachAccountOrSaysNone() {
    let question = changing(
        ["connector_tools"], from: ["connector_tools": .array([])],
        to: ["connector_tools": .array([.string("gmail__search_threads")])])
    let lines = linesOf(question)
    #expect(lines.map(\.first) == ["May use", "Becomes"])
    #expect(lines[0][1] == "No account" && lines[1][1].hasPrefix("Gmail"))
}

@MainActor @Test func aNewBriefShowsThatTheCheckMadeForTheOldOneGoes() {
    let question = changing(
        ["brief", "check"],
        from: ["brief": text("Sum up the inbox"), "check": .string("inbox-summed-up")],
        to: ["brief": text("Sum up unread mail"), "check": .string("claims")])
    let lines = linesOf(question)
    #expect(lines.map(\.first) == ["Does", "Becomes", "Check", "Becomes"])
    #expect(lines[2][1] == "Made for the old words" && lines[3][1] == "None")
}

@MainActor @Test func pausingAJobSaysSoInItsHeadingAndNamesTheJobsWork() {
    let on: [String: Json] = ["enabled": .bool(true)]
    let off: [String: Json] = ["enabled": .bool(false)]
    let pauses = changing(["enabled"], from: on, to: off)
    #expect(heading(pauses) == "Pause the job Inbox digest?")
    #expect(yes(pauses) == "Pause")
    #expect(linesOf(pauses).map(\.first) == ["When"])
    let turnsOn = changing(["enabled"], from: off, to: on)
    #expect(heading(turnsOn) == "Turn on the job Inbox digest?")
    #expect(yes(turnsOn) == "Turn on")
    // With another change beside it, the pause is a line like the others.
    let both = changing(
        ["enabled", "times"], from: on,
        to: ["enabled": .bool(false), "times": .array([.string("07:30")])])
    #expect(heading(both) == "Update the job Inbox digest?")
    #expect(linesOf(both).suffix(2) == [["It is", "On"], ["Becomes", "Paused"]])
}

@MainActor @Test(.timeLimit(.minutes(1)))
func aChangeIsMeasuredByTheOldWordsReadToTheirEnd() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let question = changing(
        ["brief"], from: ["brief": cutText("Sum up the inbox.")],
        to: ["brief": text("Sum up the inbox. Leave out the news.")])
    let body = JobsCardBody(question: question, client: rig.link.client)
    #expect(!body.isWhole)
    async let read: Void = body.readWholes()
    let call = await sentCall(farEnd)
    let whole = MarkedText(
        text: "Sum up the inbox. Leave out the news.", source: .model, unseen: [], cut: false)
    await farEnd.write(resultLine(callNumber(call), RecordBlobReturns(text: whole, atPos: 1)))
    await read
    #expect(body.isWhole)
    // Nothing of the words changes, though the start alone looked different.
    let card = body.card(zone: DrawingZone(ownerZone: nil, orThisMacs: "UTC"))
    #expect(card?.lines.isEmpty == true)
}

@MainActor @Test(.timeLimit(.minutes(1))) func eachCutTextIsReadOneAfterTheOther() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let question = proposing([
        "check_text": cutText("made-up check"), "first_look_script": cutText("made-up script"),
    ])
    let body = JobsCardBody(question: question, client: rig.link.client)
    async let read: Void = body.readWholes()
    for which in [JobsCardText.check, .firstLook] {
        let call = await sentCall(farEnd)
        #expect(body.reading == which && !body.isWhole)
        await farEnd.write(
            resultLine(callNumber(call), RecordBlobReturns(text: wholeCheck, atPos: 1)))
    }
    await read
    #expect(body.isWhole)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aCardThatLeftTheScreenReadsOnWhenItIsBack() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let question = proposing(["check_text": cutText("made-up check")])
    let body = JobsCardBody(question: question, client: rig.link.client)
    let left = Task { await body.readWholes() }
    _ = await sentCall(farEnd)
    left.cancel()
    await left.value
    // It could be read, so the yes is only put off.
    #expect(!body.cannotReadWhole && body.reading == nil && !body.isWhole)
    async let read: Void = body.readWholes()
    let again = await sentCall(farEnd)
    await farEnd.write(resultLine(callNumber(again), RecordBlobReturns(text: wholeCheck, atPos: 1)))
    await read
    #expect(body.isWhole)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aReplacedQuestionIsReadThoughTheOldReadGoesOn() async
{
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let body = JobsCardBody(
        question: proposing(["check_text": cutText("made-up old check")]), client: rig.link.client)
    async let old: Void = body.readWholes()
    let first = await sentCall(farEnd)
    body.recordChanged(
        to: proposing(["check_text": cutText("made-up new check")], shown: "made-up-new-shown"))
    async let new: Void = body.readWholes()
    let second = await sentCall(farEnd)
    await farEnd.write(resultLine(callNumber(first), RecordBlobReturns(text: wholeCheck, atPos: 1)))
    await old
    #expect(body.reading == .check && !body.isWhole)
    await farEnd.write(
        resultLine(callNumber(second), RecordBlobReturns(text: wholeCheck, atPos: 1)))
    await new
    #expect(body.isWhole && body.reading == nil)
}
