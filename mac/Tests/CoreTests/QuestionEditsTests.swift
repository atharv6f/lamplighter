// The owner's own words in place of the question's: which arguments have a
// field, what is sent to be checked, and that the yes is to the version the
// service gave a mark to.

import Core
import Foundation
import LinkRecords
import TestKit
import Testing

private func argument(_ name: String, _ text: String, cut: Bool = false) -> Json {
    .object([
        "name": .string(name),
        "value": .object([
            "text": .string(text), "source": .string("model"), "unseen": .array([]),
            "cut": .bool(cut),
        ]),
    ])
}

private func may(_ name: String, _ form: String) -> Json {
    .object(["name": .string(name), "form": .string(form)])
}

private let work: Json = .object([
    "id": .string("gmail2"), "app": .string("Gmail"), "name": .string("Work"),
    "address": .string("sam@work.example"), "why": .null,
])

private func draft(_ fields: [String: Json] = [:]) -> Question {
    let base: [String: Json] = [
        "expires_at": .string("2026-12-09T22:16:04Z"), "step": .string("s1"),
        "arguments": .array([
            argument("to", #"["mira@fenwick.example","jo@fenwick.example"]"#),
            argument("subject", "Two times"), argument("body", "Hi Mira"),
            argument("internal", "x"), argument("long", "cut he", cut: true),
        ]),
        "may_change": .array([
            .object([
                "step": .string("s1"), "accounts": .array([work]),
                "arguments": .array([
                    may("to", "lines"), may("subject", "text"), may("body", "text"),
                    may("long", "text"), may("internal", "made_up_form"),
                ]),
            ])
        ]),
    ]
    return MadeUp.question(
        "made-up-question", session: "made-up-session",
        with: base.merging(fields) { _, given in given })
}

private func params(_ line: [String: Json]) -> [String: Json] {
    guard case .object(let params) = line["params"] else { return [:] }
    return params
}

@MainActor private func field(_ name: String, of card: QuestionCard) -> EditField? {
    card.fields(of: card.changes[0]).first { $0.name == name }
}

@MainActor @Test func onlyWhatTheServiceNamesAndTheCardShowsWholeHasAField() {
    let rig = ActRig()
    let card = rig.card(draft())
    // Not the argument the service does not name in a form this app knows,
    // and not the one that is cut.
    #expect(card.fields(of: card.changes[0]).map(\.name) == ["to", "subject", "body"])
    #expect(card.canChangeWords)
    #expect(
        card.edits.value(of: field("to", of: card)!, in: card.changes[0].step)
            == "mira@fenwick.example\njo@fenwick.example")
    #expect(field("to", of: card)?.isTall == true)
    #expect(field("subject", of: card)?.isTall == false)
    #expect(card.otherAccounts(for: card.changes[0]).map(\.name) == ["Work"])
    let bare = rig.card(draft(["may_change": .null]))
    #expect(!bare.canChangeWords)
}

@MainActor @Test(.timeLimit(.minutes(1))) func theYesIsToWhatTheServiceMadeOfTheOwnersWords() async
{
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let card = rig.card(draft())
    let step = card.changes[0].step
    card.changeWords()
    card.edits.write("Hi Mira, call me.", in: field("body", of: card)!, of: step)
    // Written back as it was, a field is not a change.
    card.edits.write("Another", in: field("subject", of: card)!, of: step)
    card.edits.write("Two times", in: field("subject", of: card)!, of: step)
    card.pick(card.otherAccounts(for: card.changes[0])[0], for: step)
    await rig.arm(card)
    async let pressed: Void = card.pressYes(pick: nil)
    let check = await sentCall(farEnd)
    #expect(check["method"] == .string("question.with_changes"))
    #expect(params(check)["shown"] == .string("made-up-hash"))
    let changed: Json = .array([
        .object([
            "step": .string("s1"), "account": .string("gmail2"),
            "arguments": .array([
                .object(["name": .string("body"), "text": .string("Hi Mira, call me.")])
            ]),
        ])
    ])
    #expect(params(check)["changes"] == changed)
    #expect(card.isChecking)
    await farEnd.write(
        resultLine(
            callNumber(check),
            QuestionWithChangesReturns(
                shown: Hash(rawValue: "made-up-other-hash"), sign: nil, atPos: 2)))
    let yes = await sentCall(farEnd)
    #expect(yes["method"] == .string("question.answer"))
    #expect(params(yes)["shown"] == .string("made-up-other-hash"))
    #expect(params(yes)["changes"] == changed)
    await farEnd.write(
        resultLine(callNumber(yes), QuestionAnswerReturns(question: draft(), atPos: 3)))
    await pressed
    #expect(card.answer?.state == .done)
}

@MainActor @Test(.timeLimit(.minutes(1))) func wordsTheServiceDoesNotTakeAreNotAnswered() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let card = rig.card(draft())
    let step = card.changes[0].step
    card.changeWords()
    card.edits.write("nobody", in: field("to", of: card)!, of: step)
    await rig.arm(card)
    async let pressed: Void = card.pressYes(pick: nil)
    let check = await sentCall(farEnd)
    await farEnd.write(
        refusalLine(callNumber(check), kind: "invalid", reason: "change_does_not_fit"))
    await pressed
    #expect(card.changesTrouble != nil)
    #expect(card.answer?.state == .ready)
    #expect(await rig.link.nextIsOnlyARead(farEnd))
    #expect(
        card.edits.value(of: field("to", of: card)!, in: step) == "nobody",
        "what they wrote stays, to mend")
}

@MainActor @Test(.timeLimit(.minutes(1))) func cancelGoesBackToTheQuestionAsAsked() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let card = rig.card(draft())
    let step = card.changes[0].step
    card.changeWords()
    card.edits.write("Mine", in: field("body", of: card)!, of: step)
    card.pick(card.otherAccounts(for: card.changes[0])[0], for: step)
    card.cancelChanges()
    #expect(!card.edits.isOpen)
    #expect(card.edits.account(of: step) == nil)
    await rig.arm(card)
    async let pressed: Void = card.pressYes(pick: nil)
    let yes = await sentCall(farEnd)
    #expect(yes["method"] == .string("question.answer"))
    #expect(params(yes)["shown"] == .string("made-up-hash"))
    #expect(params(yes)["changes"] == nil)
    await farEnd.write(
        resultLine(callNumber(yes), QuestionAnswerReturns(question: draft(), atPos: 3)))
    await pressed
}

@MainActor @Test(.timeLimit(.minutes(1))) func aNoSendsNothingTheOwnerWrote() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let card = rig.card(draft())
    card.changeWords()
    card.edits.write("Mine", in: field("body", of: card)!, of: card.changes[0].step)
    await rig.arm(card)
    async let pressed: Void = card.pressUnexpected()
    let no = await sentCall(farEnd)
    #expect(params(no)["shown"] == .string("made-up-hash"))
    #expect(params(no)["changes"] == nil)
    await farEnd.write(
        resultLine(callNumber(no), QuestionAnswerReturns(question: draft(), atPos: 3)))
    await pressed
}

@MainActor @Test(.timeLimit(.minutes(1))) func anotherAccountArmsTheCardAgain() async {
    let rig = ActRig()
    let card = rig.card(draft())
    await rig.arm(card)
    card.pick(card.otherAccounts(for: card.changes[0])[0], for: card.changes[0].step)
    #expect(!card.armed.isArmed, "the card says something else now")
}

@MainActor @Test(.timeLimit(.minutes(1))) func aNewRecordDropsWhatTheOwnerWrote() async {
    let rig = ActRig()
    let card = rig.card(draft())
    card.changeWords()
    card.edits.write("Mine", in: field("body", of: card)!, of: card.changes[0].step)
    card.update(draft(["shown": .string("made-up-new-hash")]))
    #expect(!card.edits.isOpen)
    #expect(card.edits.value(of: field("body", of: card)!, in: card.changes[0].step) == "Hi Mira")
}

@MainActor @Test func whoGetsItFollowsWhatTheOwnerWrote() {
    let card = ActRig().card(
        draft([
            "action_class": .string("external_message"), "label": .string("sent_email"),
            "seen_by_others": .bool(true),
        ]))
    #expect(
        card.whoGetsIt?.names.map(\.text.text) == ["mira@fenwick.example", "jo@fenwick.example"])
    card.changeWords()
    card.edits.write(
        " ann@fenwick.example \n\n", in: field("to", of: card)!, of: card.changes[0].step)
    #expect(card.whoGetsIt?.names.map(\.text.text) == ["ann@fenwick.example"])
    #expect(card.whoGetsIt?.names.first?.text.source == .you)
    card.cancelChanges()
    #expect(card.whoGetsIt?.names.count == 2)
}

@MainActor @Test func aChannelsNameGoesWhenTheOwnerPicksAnotherAccount() {
    let card = ActRig().card(
        draft([
            "action_class": .string("external_message"), "seen_by_others": .bool(true),
            "arguments": .array([argument("channel_id", "C0MADEUP")]),
            "goes_to": .object([
                "id": .string("C0MADEUP"),
                "name": .object([
                    "text": .string("#launch"), "source": .string("outside"),
                    "unseen": .array([]), "cut": .bool(false),
                ]),
            ]),
        ]))
    #expect(card.whoGetsIt?.names.map(\.text.text) == ["#launch"])
    card.pick(card.otherAccounts(for: card.changes[0])[0], for: card.changes[0].step)
    #expect(card.whoGetsIt?.names.map(\.text.text) == ["C0MADEUP"])
    #expect(card.whoGetsIt?.names.first?.note == QuestionWords.onlyChannelID)
}

@MainActor @Test func aListReadsAsLinesOnlyWhereTheServiceSaysItIsOne() {
    let raw = #"["mira@fenwick.example","jo@fenwick.example"]"#
    let card = ActRig().card(draft())
    let change = card.changes[0]
    #expect(
        card.shown(change.arguments[0], in: change).text
            == "mira@fenwick.example\njo@fenwick.example")
    #expect(card.shown(change.arguments[1], in: change) == change.arguments[1].value)
    let bare = ActRig().card(draft(["may_change": .null]))
    #expect(bare.shown(bare.changes[0].arguments[0], in: bare.changes[0]).text == raw)
    // A text with a line break in it would read as two addresses.
    let broken = ActRig().card(
        draft(["arguments": .array([argument("to", #"["mira@fenwick.example\njo"]"#)])]))
    #expect(broken.fields(of: broken.changes[0]).isEmpty)
}
