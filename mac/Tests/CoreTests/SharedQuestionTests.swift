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
    #expect(asked.heading == .asks("Make these 4 changes?", target: nil))
    let headings = asked.changes.map(\.heading)
    #expect(headings[0] == .asks("Change this file?", target: asked.target))
    guard case .asks("Save this file?", let plan) = headings[1],
        case .harness(let third) = headings[2],
        case .harness(let fourth) = headings[3]
    else {
        Issue.record("A change is not named")
        return
    }
    #expect(plan?.text == "plan.md" && third.text == "somewhere" && fourth.text == "write_file")
    // A question about one change reads as it always did.
    #expect(question([]).heading == .asks("Change this file?", target: asked.target))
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

@Test func theWordsOfTheCardSpeakOfAllTheChanges() {
    func said(_ asked: Question) -> AskWords {
        askWords(for: asked, now: now, in: DrawingZone(ownerZone: nil, orThisMacs: "UTC"))
    }
    let plain = said(question([also("t2", label: "wrote_file", target: "plan.md")]))
    #expect(plain.yes == "Do them all" && plain.no == "Do none")
    #expect(plain.sentence.text.contains("An undo can put them all back"))
    let mixed = said(
        question([also("t2", label: "wrote_file", target: "plan.md", canUndo: false, outward: true)]
        ))
    #expect(mixed.sentence.text.contains("Not all of them can be undone"))
    #expect(mixed.sentence.text.contains("At least one of them sends something off this Mac"))
    let touched = said(
        question(
            [also("t2", label: "wrote_file", target: "plan.md")], level: "strong",
            why: "others_see"))
    #expect(touched.yes == "Do them all, with Touch ID")
    #expect(touched.sentence.text.contains("Someone else will see this"))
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
