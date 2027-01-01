// A question for several changes of one reply: the card lists each with its own
// arguments, waits for every one of them whole, and its words speak of all.

import Core
import Foundation
import LinkRecords
import TestKit
import Testing

private let now = Date(timeIntervalSince1970: 1_796_854_504)

private func argument(_ name: String, _ text: String, cut: Bool = false) -> Json {
    var value: [String: Json] = [
        "text": .string(text), "source": .string("model"), "unseen": .array([]), "cut": .bool(cut),
    ]
    if cut { value["whole"] = .object(["id": .string("made-up-blob"), "bytes": .int(60)]) }
    return .object(["name": .string(name), "value": .object(value)])
}

private func words(_ text: String) -> Json {
    .object([
        "text": .string(text), "source": .string("model"), "unseen": .array([]),
        "cut": .bool(false),
    ])
}

/// One more change of the question.
private func also(
    _ step: String, label: String, target: String?, cut: Bool = false, canUndo: Bool = true,
    outward: Bool = false
) -> Json {
    .object([
        "step": .string(step), "tool": .string("write_file"), "label": .string(label),
        "target": target.map(words) ?? .null, "action_class": .string("reversible_write"),
        "arguments": .array([argument("content", "made-up", cut: cut)]),
        "can_undo": .bool(canUndo), "outward": .bool(outward),
    ])
}

private func question(_ more: [Json], level: String = "press", why: String? = nil) -> Question {
    MadeUp.question(
        "q1", session: "s1",
        with: [
            "step": .string("t1"), "tool": .string("edit_file"), "label": .string("edited_file"),
            "target": words("notes.md"), "action_class": .string("reversible_write"),
            "arguments": .array([
                argument("path", "notes.md"), argument("old_text", "a"), argument("new_text", "b"),
            ]),
            "also": .array(more), "can_undo": .bool(true), "level": .string(level),
            "why_strong": why.map { .string($0) } ?? .null,
            "expires_at": .string("2026-12-09T22:16:04Z"),
        ])
}

@Test func theHeadingSaysHowManyAndEachChangeIsNamed() {
    let asked = question([
        also("t2", label: "wrote_file", target: "plan.md"),
        also("t3", label: "made_up_label", target: "somewhere"),
        also("t4", label: "made_up_label", target: nil),
    ])
    #expect(asked.heading == .asks("Allow 4 actions?", target: nil))
    let headings = asked.changes.map(\.heading)
    #expect(headings[0] == .asks("Edit file?", target: asked.target))
    guard case .asks("Save file?", let plan) = headings[1],
        case .harness(let third) = headings[2],
        case .harness(let fourth) = headings[3]
    else {
        Issue.record("A change is not named")
        return
    }
    #expect(plan?.text == "plan.md" && third.text == "somewhere" && fourth.text == "Write a file")
    // A question about one change reads as it always did.
    #expect(question([]).heading == .asks("Edit file?", target: asked.target))
    #expect(question([]).changes.count == 1)
}

@Test func eachChangeSaysTheAccountItGoesTo() throws {
    guard case .object(var draft) = also("t2", label: "made_up_label", target: nil) else {
        Issue.record("A made-up change is no object")
        return
    }
    draft["account"] = .object([
        "id": .string("gmail2"), "app": .string("Gmail"), "name": .string("Work"),
        "address": .string("sam@halyard.example"), "why": .string("there"),
    ])
    let changes = question([.object(draft)]).changes
    #expect(changes[0].account == nil)
    let account = try #require(changes[1].account)
    #expect(account.id == "gmail2" && account.name == "Work")
}

@MainActor @Test(.timeLimit(.minutes(1))) func theYesWaitsForTheCutTextOfEveryChange() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let card = rig.card(question([also("t2", label: "wrote_file", target: "plan.md", cut: true)]))
    await rig.arm(card)
    #expect(card.changes[0].edit.map(\.kind) == [.removed, .added])
    #expect(card.named(in: card.changes[1]).map(\.argument.name) == ["content"])
    #expect(card.controls(.yes, pick: nil, now: now).yes == .notWhole)
    #expect(card.controls(.yes, pick: nil, now: now).no == .enabled)
    async let shown: Void = card.showWhole(argument: 0, ofChange: 1)
    let read = await sentCall(farEnd)
    let whole = MarkedText(text: "made-up, whole", source: .model, unseen: [], cut: false)
    await farEnd.write(resultLine(callNumber(read), RecordBlobReturns(text: whole, atPos: 1)))
    await shown
    #expect(card.changes[1].arguments[0].value == whole)
    await rig.arm(card)
    #expect(card.controls(.yes, pick: nil, now: now).yes == .enabled)
}

@Test func theAnswersAreForAllTheChanges() {
    let several = askWords(for: question([also("t2", label: "wrote_file", target: "plan.md")]))
    #expect(several.yes == "Allow" && several.no == "Don't allow")
}

private func emails(_ count: Int) -> Question {
    let mail = { (step: String) -> Json in
        .object([
            "step": .string(step), "tool": .string("send_email"), "label": .string("sent_email"),
            "target": .null, "action_class": .string("external_message"),
            "arguments": .array([argument("to", step + "@example.org")]),
            "can_undo": .bool(false), "outward": .bool(true), "seen_by_others": .bool(true),
        ])
    }
    guard case .object(let first) = mail("t1") else { return question([]) }
    return MadeUp.question(
        "q1", session: "s1",
        with: first.merging([
            "also": .array((2...count).map { mail("t\($0)") }), "level": .string("press"),
            "expires_at": .string("2026-12-09T22:16:04Z"),
        ]) { $1 })
}

@MainActor @Test(.timeLimit(.minutes(1))) func theTitleCountsTheEmailsThatAreTicked() async {
    let rig = ActRig()
    let card = rig.card(emails(3))
    #expect(card.heading == .asks("Send 3 emails?", target: nil))
    #expect(askWords(for: card.question).yes == "Send")
    await rig.arm(card)
    card.include(false, ItemId(rawValue: "t2"))
    #expect(card.heading == .asks("Send 2 emails?", target: nil))
    #expect(!card.armed.isArmed, "the yes says something else now")
    card.include(false, ItemId(rawValue: "t1"))
    #expect(card.heading == .asks("Send 1 email?", target: nil))
    card.include(false, ItemId(rawValue: "t3"))
    await rig.arm(card)
    #expect(card.controls(.yes, pick: nil, now: now).yes == .nothingTicked)
    #expect(card.controls(.yes, pick: nil, now: now).no == .enabled)
    card.include(true, ItemId(rawValue: "t3"))
    await rig.arm(card)
    #expect(card.controls(.yes, pick: nil, now: now).yes == .enabled)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aYesToSomeOfThemLeavesTheRestOut() async throws {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let card = rig.card(emails(3))
    card.include(false, ItemId(rawValue: "t2"))
    await rig.arm(card)
    async let pressed: Void = card.pressYes(pick: nil)
    let asks = await sentCall(farEnd)
    #expect(asks["method"] == .string("question.with_changes"))
    let left: Json = .array([
        .object(["step": .string("t2"), "arguments": .array([]), "leave_out": .bool(true)])
    ])
    guard case .object(let asked) = asks["params"] else {
        Issue.record("no params")
        return
    }
    #expect(asked["changes"] == left)
    await farEnd.write(
        resultLine(
            callNumber(asks),
            QuestionWithChangesReturns(shown: Hash(rawValue: "made-up two"), atPos: 1)))
    while rig.runner.held.all.isEmpty, !Task.isCancelled { await Task.yield() }
    #expect(rig.runner.held.all.map(\.words) == ["Sending 2 emails"])
    while rig.clock.waitCount < 2, !Task.isCancelled { await Task.yield() }
    rig.clock.advance(by: Limits.sendWaitsSeconds)
    let sent = await sentCall(farEnd)
    await farEnd.write(
        resultLine(callNumber(sent), QuestionAnswerReturns(question: emails(3), atPos: 2)))
    await pressed
    guard case .object(let params) = sent["params"] else {
        Issue.record("no params")
        return
    }
    #expect(params["changes"] == left && params["shown"] == .string("made-up two"))
}

@MainActor @Test(.timeLimit(.minutes(1))) func theYesWaitsUntilTheEndOfTheCardWasInSight() async {
    let rig = ActRig()
    let card = rig.card(question([]))
    await rig.arm(card)
    func yes() -> AnswerControl { card.controls(.yes, pick: nil, now: now).yes }
    // A card that fits, and one no box holds, ask for nothing more.
    #expect(yes() == .enabled)
    card.boxShows(to: 180, of: 180)
    #expect(yes() == .enabled)
    // One line more than fits.
    card.boxShows(to: 220, of: 240)
    #expect(yes() == .notWhole && card.controls(.yes, pick: nil, now: now).no == .enabled)
    card.boxShows(to: 230, of: 240)
    #expect(yes() == .notWhole)
    card.boxShows(to: 240, of: 240)
    #expect(yes() == .enabled)
    // Read once, it may be scrolled back up.
    card.boxShows(to: 220, of: 240)
    #expect(yes() == .enabled)
    // A cut text shown whole makes it taller, and that part was not seen.
    card.boxShows(to: 240, of: 900)
    #expect(yes() == .notWhole)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aNewRecordAsTallAsTheOldIsReadAgain() async {
    let rig = ActRig()
    let card = rig.card(question([]))
    card.boxShows(to: 240, of: 240)
    card.boxShows(to: 220, of: 240)
    #expect(!card.hasMoreBelow)
    card.update(MadeUp.question("q1", session: "s1", with: ["shown": .string("another")]))
    #expect(card.hasMoreBelow)
}
