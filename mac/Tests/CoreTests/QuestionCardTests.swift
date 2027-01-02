// A question's card: each answer sends the drawn mark, only once armed;
// the yes waits for every text whole and every field shown; and the answers
// follow whether the question is open, its time, and the source's state.
// The reader's card shows the question whole and offers no answer.

import Core
import Foundation
import LinkRecords
import TestKit
import Testing

private let beforeItCloses = Date(timeIntervalSince1970: 1_796_854_504)
private let afterItCloses = Date(timeIntervalSince1970: 1_796_854_600)

private let cutArgument: Json = .object([
    "name": .string("url"),
    "value": .object([
        "text": .string("https://example.invalid/a"), "source": .string("model"),
        "unseen": .array([]), "cut": .bool(true),
        "whole": .object(["id": .string("made-up-blob"), "bytes": .int(60)]),
    ]),
])

/// A part a test plugs in, whole or not, that keeps the records it is told
/// of.
@MainActor private final class MadeUpPart: CardPart {
    var isWhole: Bool
    var cannotReadWhole = false
    var told: [Question] = []
    init(isWhole: Bool) { self.isWhole = isWhole }
    func recordChanged(to question: Question) { told.append(question) }
}

extension ActRig {
    /// A card for the question, held open in the store.
    func card(_ question: Question, parts: [CardField: any CardPart] = [:]) -> QuestionCard {
        _ = link.store.applySnapshot(MadeUp.snapshot(head: 1, questions: [question]))
        return QuestionCard(question: question, runner: runner, clock: clock, parts: parts)
    }

    func arm(_ card: QuestionCard) async {
        card.armed.appeared()
        while clock.waitCount == 0, !Task.isCancelled {
            await Task.yield()
        }
        clock.advance(by: Limits.armedAfterSeconds)
        while !card.armed.isArmed, !Task.isCancelled {
            await Task.yield()
        }
    }
}

private func question(_ fields: [String: Json] = [:]) -> Question {
    // A minute after the rig's clock starts.
    let closing: [String: Json] = ["expires_at": .string("2026-12-09T22:16:04Z")]
    return MadeUp.question(
        "made-up-question", session: "made-up-session",
        with: fields.merging(closing) { given, _ in given })
}

@MainActor @Test(.timeLimit(.minutes(1))) func eachAnswerSendsTheDrawnMarkOnceArmed() async {
    for (answer, word) in [(0, "no"), (1, "unexpected"), (2, "yes")] {
        let rig = ActRig()
        let farEnd = await rig.link.connect()
        let card = rig.card(question())
        await card.pressNo()
        #expect(await rig.link.nextIsOnlyARead(farEnd), "\(word) before armed")
        await rig.arm(card)
        async let pressed: Void = {
            switch answer {
            case 0: await card.pressNo()
            case 1: await card.pressUnexpected()
            default: await card.pressYes(pick: nil)
            }
        }()
        let sent = await sentCall(farEnd)
        await farEnd.write(
            resultLine(callNumber(sent), QuestionAnswerReturns(question: question(), atPos: 2)))
        await pressed
        #expect(sent["method"] == .string("question.answer"))
        guard case .object(let params) = sent["params"] else {
            Issue.record("no params")
            return
        }
        #expect(params["answer"] == .string(word))
        #expect(params["shown"] == .string("made-up-hash"))
        #expect(params["question"] == .string("made-up-question"))
        #expect(params["proof"] == nil)
    }
}

@MainActor @Test(.timeLimit(.minutes(1))) func aStrongYesSendsItsProofInTheAnswer() async {
    let rig = ActRig(presence: ScriptedPresence(answers: [.confirmedByTouchID]))
    let farEnd = await rig.link.connect()
    let card = rig.card(question(["level": .string("strong")]))
    await rig.arm(card)
    await card.pressYes(pick: nil)
    #expect(await rig.link.nextIsOnlyARead(farEnd))
    async let pressed: Void = card.pressYes(pick: .presence)
    let sent = await sentCall(farEnd)
    await farEnd.write(
        resultLine(callNumber(sent), QuestionAnswerReturns(question: question(), atPos: 2)))
    await pressed
    guard case .object(let params) = sent["params"] else {
        Issue.record("no params")
        return
    }
    #expect(params["answer"] == .string("yes"))
    #expect(params["proof"] == .object(["kind": .string("presence"), "by": .string("touch_id")]))
}

private let offersARule: [String: Json] = [
    "always": .array([.string("sips"), .string("*")]),
    "accepts_always": .array([.string("signature"), .string("presence")]),
    "sign": .string("made-up yes"), "sign_always": .string("made-up yes, and always"),
]

@MainActor @Test(.timeLimit(.minutes(1))) func alwaysAllowIsAYesThatAsksForTheRule() async {
    let keys = KeysInMemory()
    guard case .made(let key) = await keys.makeKey() else {
        Issue.record("no key")
        return
    }
    let rig = ActRig(keys: keys)
    let farEnd = await rig.link.connect()
    let card = rig.card(question(offersARule))
    #expect(card.alwaysAllows == "sips")
    let pick = ProofPick.signature(key: key.id)
    // A plain yes to it takes only a press. The rule gives more power.
    #expect(card.accepts.isEmpty)
    card.isAlways = true
    #expect(card.accepts == [.signature, .presence])
    await card.pressYes(pick: pick)
    #expect(await rig.link.nextIsOnlyARead(farEnd), "before armed")
    await rig.arm(card)
    async let pressed: Void = card.pressYes(pick: pick)
    let sent = await sentCall(farEnd)
    await farEnd.write(
        resultLine(callNumber(sent), QuestionAnswerReturns(question: question(), atPos: 2)))
    await pressed
    guard case .object(let params) = sent["params"] else {
        Issue.record("no params")
        return
    }
    #expect(params["answer"] == .string("yes"))
    #expect(params["always"] == .bool(true))
    // The text that names the rule, never the one of a plain yes.
    let signature = Data(Array("\(key.id):made-up yes, and always".utf8)).base64EncodedString()
    #expect(
        params["proof"]
            == .object([
                "kind": .string("signature"), "key": .string(key.id),
                "signature": .string(signature),
            ]))
}

@MainActor @Test(.timeLimit(.minutes(1))) func afterARefusedAlwaysTheYesForThisTimeStillWorks()
    async
{
    let rig = ActRig(
        presence: ScriptedPresence(answers: [.confirmedByTouchID, .confirmedByTouchID]))
    let farEnd = await rig.link.connect()
    let card = rig.card(question(offersARule))
    await rig.arm(card)
    card.isAlways = true
    async let always: Void = card.pressYes(pick: .presence)
    let refused = await sentCall(farEnd)
    await farEnd.write(
        refusalLine(callNumber(refused), madeUpRefusal("bad_setting", kind: .invalidInput)))
    await always
    card.isAlways = false
    async let once: Void = card.pressYes(pick: nil)
    let sent = await sentCall(farEnd)
    await farEnd.write(
        resultLine(callNumber(sent), QuestionAnswerReturns(question: question(), atPos: 2)))
    await once
    guard case .object(let params) = sent["params"] else {
        Issue.record("no params")
        return
    }
    #expect(params["answer"] == .string("yes"))
    #expect(params["always"] == nil)
}

@MainActor @Test(.timeLimit(.minutes(1))) func openingAFolderOnlyToReadSignsItsOwnText() async {
    let keys = KeysInMemory()
    guard case .made(let key) = await keys.makeKey() else {
        Issue.record("no key")
        return
    }
    let rig = ActRig(keys: keys)
    let farEnd = await rig.link.connect()
    let asks: [String: Json] = [
        "level": .string("strong"), "sign": .string("made-up yes"),
        "sign_read_only": .string("made-up yes, only to read"),
        "opens": .object(["path": .string("/made-up"), "access": .string("change")]),
    ]
    let card = rig.card(question(asks))
    #expect(card.opensOnlyToRead)
    let pick = ProofPick.signature(key: key.id)
    await card.pressReadOnly(pick: pick)
    #expect(await rig.link.nextIsOnlyARead(farEnd), "before armed")
    await rig.arm(card)
    async let pressed: Void = card.pressReadOnly(pick: pick)
    let sent = await sentCall(farEnd)
    await farEnd.write(
        resultLine(callNumber(sent), QuestionAnswerReturns(question: question(), atPos: 2)))
    await pressed
    guard case .object(let params) = sent["params"] else {
        Issue.record("no params")
        return
    }
    #expect(params["answer"] == .string("yes"))
    #expect(params["read_only"] == .bool(true))
    let signature = Data(Array("\(key.id):made-up yes, only to read".utf8)).base64EncodedString()
    #expect(
        params["proof"]
            == .object([
                "kind": .string("signature"), "key": .string(key.id),
                "signature": .string(signature),
            ]))
}

@MainActor @Test func onlyAnAskToChangeCanBeAnsweredWithLess() {
    let read: Json = .object(["path": .string("/made-up"), "access": .string("read")])
    let rig = ActRig()
    #expect(!rig.card(question(["level": .string("strong"), "opens": read])).opensOnlyToRead)
    #expect(!rig.card(question(["level": .string("strong")])).opensOnlyToRead)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aQuestionThatOffersNoRuleTakesNoAlways() async {
    let another: Json = .array([.string("sips"), .string("-z")])
    for fields: [String: Json] in [[:], ["always": another]] {
        let rig = ActRig()
        let farEnd = await rig.link.connect()
        let card = rig.card(question(fields))
        await rig.arm(card)
        #expect(card.alwaysAllows == nil)
        card.isAlways = true
        async let pressed: Void = card.pressYes(pick: nil)
        let sent = await sentCall(farEnd)
        await farEnd.write(
            resultLine(callNumber(sent), QuestionAnswerReturns(question: question(), atPos: 2)))
        await pressed
        guard case .object(let params) = sent["params"] else {
            Issue.record("no params")
            return
        }
        #expect(params["always"] == nil)
    }
}

@MainActor @Test(.timeLimit(.minutes(1))) func aFolderIsOpenedOnlyToReadWithAPress() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let card = rig.card(
        question(["opens": .object(["path": .string("/made-up"), "access": .string("change")])]))
    await rig.arm(card)
    async let pressed: Void = card.pressReadOnly(pick: nil)
    let sent = await sentCall(farEnd)
    await farEnd.write(
        resultLine(callNumber(sent), QuestionAnswerReturns(question: question(), atPos: 2)))
    await pressed
    guard case .object(let params) = sent["params"] else {
        Issue.record("no params")
        return
    }
    #expect(params["read_only"] == .bool(true) && params["proof"] == nil)
}

@MainActor @Test(.timeLimit(.minutes(1))) func theYesWaitsForEveryCutTextReadWhole() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let card = rig.card(question(["arguments": .array([cutArgument])]))
    await rig.arm(card)
    #expect(
        card.controls(.yes, pick: nil, now: beforeItCloses)
            == AnswerControls(no: .enabled, yes: .notWhole))
    async let shown: Void = card.showWhole(argument: 0)
    let read = await sentCall(farEnd)
    let whole = MarkedText(
        text: "https://example.invalid/a/whole", source: .model, unseen: [], cut: false)
    await farEnd.write(resultLine(callNumber(read), RecordBlobReturns(text: whole, atPos: 1)))
    await shown
    #expect(card.changes[0].arguments[0].value == whole)
    #expect(!card.armed.isArmed, "the card grew, so it is armed again from zero")
    await rig.arm(card)
    #expect(
        card.controls(.yes, pick: nil, now: beforeItCloses)
            == AnswerControls(no: .enabled, yes: .enabled))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aFieldWithNoPartOrAPartNotWholeDisablesTheYes() async
{
    let skill: [String: Json] = ["label": .string("proposed_skill")]
    let rig = ActRig()
    let bare = rig.card(question(skill))
    await rig.arm(bare)
    #expect(bare.fieldsNotShown == [.skill])
    #expect(bare.controls(.yes, pick: nil, now: beforeItCloses).yes == .fieldNotShown)
    let part = MadeUpPart(isWhole: false)
    let plugged = rig.card(question(skill), parts: [.skill: part])
    await rig.arm(plugged)
    #expect(plugged.controls(.yes, pick: nil, now: beforeItCloses).yes == .notWhole)
    part.isWhole = true
    #expect(plugged.controls(.yes, pick: nil, now: beforeItCloses).yes == .enabled)
    part.cannotReadWhole = true
    #expect(plugged.controls(.yes, pick: nil, now: beforeItCloses).yes == .cannotReadWhole)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aPartIsToldOfANewRecordOnlyWhenItsMarkChanged()
    async
{
    let skill: [String: Json] = ["label": .string("proposed_skill")]
    let rig = ActRig()
    let part = MadeUpPart(isWhole: true)
    let card = rig.card(question(skill), parts: [.skill: part])
    card.update(question(skill.merging(["rule": .string("made-up other rule")]) { $1 }))
    #expect(part.told.isEmpty)
    let newer = question(skill.merging(["shown": .string("made-up-new-hash")]) { $1 })
    card.update(newer)
    #expect(part.told.map(\.shown) == [newer.shown])
}

@MainActor @Test(.timeLimit(.minutes(1))) func answersAreOfferedOnlyForAnOpenQuestionInTime() async
{
    let rig = ActRig()
    let card = rig.card(question())
    await rig.arm(card)
    let closed = AnswerControls(no: .closed, yes: .closed)
    #expect(card.controls(.yes, pick: nil, now: afterItCloses) == closed)
    let waiting = question([
        "answer_waiting": .object(["answer": .string("yes"), "at": .string("2026-12-09T22:14:04Z")])
    ])
    card.update(waiting)
    #expect(
        card.controls(.yes, pick: nil, now: beforeItCloses)
            == AnswerControls(no: .notOpen, yes: .notOpen))
    let notHeld = QuestionCard(
        question: question(["id": .string("made-up-other")]), runner: rig.runner, clock: rig.clock)
    #expect(notHeld.controls(.yes, pick: nil, now: beforeItCloses).no == .notOpen)
}

@MainActor @Test(.timeLimit(.minutes(1))) func theAnswersFollowTheSourcesState() async {
    let rig = ActRig()
    let card = rig.card(question())
    await rig.arm(card)
    let safeMode = MaySend.disabled(.safeMode)
    #expect(
        card.controls(safeMode, pick: nil, now: beforeItCloses)
            == AnswerControls(no: .disabled(safeMode), yes: .disabled(safeMode)))
    #expect(
        card.controls(.leftOut, pick: nil, now: beforeItCloses)
            == AnswerControls(no: .leftOut, yes: .leftOut))
}

@MainActor @Test(.timeLimit(.minutes(1))) func theYesFollowsTheLevelAndTheProof() async {
    let rig = ActRig()
    let strong = rig.card(question(["level": .string("strong")]))
    await rig.arm(strong)
    #expect(strong.controls(.yes, pick: .presence, now: beforeItCloses).yes == .enabled)
    #expect(
        strong.controls(.yes, pick: .needsThisMacsKey, now: beforeItCloses).yes == .needsThisMacsKey
    )
    #expect(strong.controls(.yes, pick: nil, now: beforeItCloses).yes == .cannotConfirmHere)
    let unknown = rig.card(question(["level": .string("made_up")]))
    await rig.arm(unknown)
    #expect(
        unknown.controls(.yes, pick: .presence, now: beforeItCloses)
            == AnswerControls(no: .enabled, yes: .needsNewerApp))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aQuestionWhoseMarkChangedIsDrawnAnewAndArmedAgain()
    async
{
    let rig = ActRig()
    let card = rig.card(question())
    await rig.arm(card)
    card.update(question(["rule": .string("made-up other rule")]))
    #expect(card.armed.isArmed)
    card.update(
        question(["shown": .string("made-up-new-hash"), "arguments": .array([cutArgument])]))
    #expect(!card.armed.isArmed)
    #expect(card.question.shown == Hash(rawValue: "made-up-new-hash"))
    #expect(card.changes[0].arguments.count == 1)
}

@MainActor @Test(.timeLimit(.minutes(1))) func anArgumentThatCannotBeReadWholeTakesNoYes() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let card = rig.card(question(["arguments": .array([cutArgument])]))
    async let shown: Void = card.showWhole(argument: 0)
    let read = await sentCall(farEnd)
    await farEnd.write(refusalLine(callNumber(read), kind: "invalid_input", reason: "no_such"))
    await shown
    await rig.arm(card)
    #expect(card.cannotReadWhole)
    #expect(
        card.controls(.yes, pick: nil, now: beforeItCloses)
            == AnswerControls(no: .enabled, yes: .cannotReadWhole))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aQuestionThatEndedTakesNoAnswer() async {
    let rig = ActRig()
    let card = rig.card(question())
    await rig.arm(card)
    // The stream brought its ending before the store let it go.
    card.update(question(["ending": .string("yes")]))
    #expect(
        card.controls(.yes, pick: nil, now: beforeItCloses)
            == AnswerControls(no: .notOpen, yes: .notOpen))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aMarkThatChangesWhileProvingTakesThePromptBack()
    async
{
    let rig = ActRig()
    _ = await rig.link.connect()
    let strong = question(["level": .string("strong")])
    let card = rig.card(strong)
    await rig.arm(card)
    Task { await card.pressYes(pick: .presence) }
    while !(await rig.presence.isAsking), !Task.isCancelled {
        await Task.yield()
    }
    card.update(question(["level": .string("strong"), "shown": .string("made-up-new-hash")]))
    #expect(card.answer?.state == .ended(.recordChanged))
    while await rig.presence.isAsking, !Task.isCancelled {
        await Task.yield()
    }
}

@MainActor @Test(.timeLimit(.minutes(1))) func aSavedAnswerTurnedDownIsSaidAndAnsweredAgain() async
{
    let rig = ActRig()
    let waiting: Json = .object(["answer": .string("yes"), "at": .string("2026-12-09T22:15:30Z")])
    let card = rig.card(question())
    await rig.arm(card)
    card.update(question(["answer_waiting": waiting]))
    #expect(!card.answerNotTaken)
    #expect(card.controls(.yes, pick: nil, now: beforeItCloses).no == .notOpen)
    card.update(question())
    #expect(card.answerNotTaken)
    #expect(card.controls(.yes, pick: nil, now: beforeItCloses).no == .enabled)
    card.update(question())
    #expect(card.answerNotTaken)
    card.update(question(["answer_waiting": waiting]))
    #expect(!card.answerNotTaken)
    card.update(question())
    card.update(question(["ending": .string("no")]))
    #expect(!card.answerNotTaken)
}

@MainActor @Test(.timeLimit(.minutes(1))) func theAnswersCloseWhenTheCardsClockPassesItsTime() async
{
    let rig = ActRig()
    let card = rig.card(question())
    await rig.arm(card)
    #expect(card.controls(.yes, pick: nil).no == .enabled)
    let waits = rig.clock.waitCount
    let watching = Task { await card.waitForItsTime() }
    while rig.clock.waitCount == waits, !Task.isCancelled {
        await Task.yield()
    }
    // Arming took one second of the minute it was open for.
    rig.clock.advance(by: 58)
    await Task.yield()
    #expect(!card.timeIsUp)
    rig.clock.advance(by: 1)
    await watching.value
    #expect(card.timeIsUp)
    #expect(card.controls(.yes, pick: nil) == AnswerControls(no: .closed, yes: .closed))
}

@MainActor @Test(.timeLimit(.minutes(1)))
func anAnswerRefusedAsNotOpenOffersNoneUntilTheStreamSpeaks()
    async
{
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let card = rig.card(question())
    await rig.arm(card)
    async let pressed: Void = card.pressNo()
    let sent = await sentCall(farEnd)
    await farEnd.write(refusalLine(callNumber(sent), kind: "conflict", reason: "not_open"))
    await pressed
    #expect(card.refusedAsNotOpen)
    #expect(card.controls(.yes, pick: nil, now: beforeItCloses).no == .notOpen)
    card.update(question())
    #expect(card.controls(.yes, pick: nil, now: beforeItCloses).no == .enabled)
}

@MainActor @Test(.timeLimit(.minutes(1))) func anotherRefusalLeavesTheAnswersOffered() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let card = rig.card(question())
    await rig.arm(card)
    async let pressed: Void = card.pressNo()
    let sent = await sentCall(farEnd)
    await farEnd.write(refusalLine(callNumber(sent), kind: "denied", reason: "proof_refused"))
    await pressed
    #expect(!card.refusedAsNotOpen)
    #expect(card.controls(.yes, pick: nil, now: beforeItCloses).no == .enabled)
}

@MainActor @Test(.timeLimit(.minutes(1))) func theReadersCardShowsTheQuestionWholeAndTakesNoAnswer()
    async
{
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let asked = question(["arguments": .array([cutArgument])])
    _ = rig.link.store.applySnapshot(MadeUp.snapshot(head: 1, questions: [asked]))
    let card = QuestionCard(question: asked, readingThrough: rig.link.client, clock: rig.clock)
    await rig.arm(card)
    // Whatever the source's state says, the reader's card offers no answer.
    #expect(
        card.controls(.yes, pick: .presence, now: beforeItCloses)
            == AnswerControls(no: .leftOut, yes: .leftOut))
    await card.pressNo()
    await card.pressUnexpected()
    // The first call that reaches the service is the read of the cut text:
    // the presses sent nothing.
    async let shown: Void = card.showWhole(argument: 0)
    let read = await sentCall(farEnd)
    #expect(read["method"] == .string(Calls.recordBlob.row.name))
    let whole = MarkedText(
        text: "https://example.invalid/a/whole", source: .model, unseen: [], cut: false)
    await farEnd.write(resultLine(callNumber(read), RecordBlobReturns(text: whole, atPos: 1)))
    await shown
    #expect(card.changes[0].arguments[0].value == whole)
}

private func argument(_ name: String, _ text: String, cut: Bool = false) -> Json {
    var value: [String: Json] = [
        "text": .string(text), "source": .string("model"), "unseen": .array([]),
        "cut": .bool(cut),
    ]
    if cut { value["whole"] = .object(["id": .string("made-up-blob"), "bytes": .int(60)]) }
    return .object(["name": .string(name), "value": .object(value)])
}

private func editQuestion(newTextCut: Bool = false, replaceAll: String = "false") -> Question {
    question([
        "label": .string("edited_file"),
        "arguments": .array([
            argument("path", "notes.md"), argument("old_text", "Rent: 900"),
            argument("new_text", "Rent: 950", cut: newTextCut),
            argument("replace_all", replaceAll),
        ]),
    ])
}

@MainActor @Test func anEditIsAskedAboutByTheLinesItChanges() {
    let card = ActRig().card(editQuestion())
    #expect(card.changes[0].edit.map(\.kind) == [.removed, .added])
    #expect(card.named(in: card.changes[0]).map(\.argument.name) == ["path"])
    // Each place it finds, and not only one, is worth saying.
    let everywhere = ActRig().card(editQuestion(replaceAll: "true"))
    #expect(
        everywhere.named(in: everywhere.changes[0]).map(\.argument.name) == ["path", "replace_all"])
    // Another call with the same two names is no edit of a file.
    let other = ActRig().card(
        question(["arguments": .array([argument("old_text", "a"), argument("new_text", "b")])]))
    #expect(other.changes[0].edit == [])
    #expect(other.named(in: other.changes[0]).map(\.index) == [0, 1])
}

/// A change of a made-up skill, its lines as the one argument that lists them.
private func skillQuestion(changes: String) -> Question {
    question([
        "label": .string("changed_skill"),
        "arguments": .array([
            argument("skill", "trip-plan"), argument("changes", changes),
            argument("what_changed", "Went by train"), argument("outside", "true"),
            argument("kept_here", "true"),
            // An older question's name for it.
            argument("private", "true"),
        ]),
    ])
}

@MainActor @Test func aSkillIsAskedAboutByTheLinesThatChange() {
    let card = ActRig().card(
        skillQuestion(
            changes: #"[{"new":"Go by train.","old":"Go by car."},{"new":"Pack light.","old":""}]"#
        ))
    #expect(card.changes[0].edit.map(\.kind) == [.removed, .added, .added])
    #expect(
        card.changes[0].edit.map(\.pieces) == [
            [.shown("Go by car.")], [.shown("Go by train.")], [.shown("Pack light.")],
        ])
    // The heading names the skill, and the reason says what was read.
    #expect(card.named(in: card.changes[0]).map(\.argument.name) == ["what_changed"])
    let out = ActRig().card(skillQuestion(changes: #"[{"new":"","old":"Go by car."}]"#))
    #expect(out.changes[0].edit.map(\.kind) == [.removed])
}

@MainActor @Test func aHiddenCharacterInAChangedLineIsNamed() {
    let card = ActRig().card(
        skillQuestion(changes: #"[{"new":"Go\u200b by train.","old":""}]"#))
    #expect(
        card.changes[0].edit.map(\.pieces) == [
            [.shown("Go"), .unseen("ZERO WIDTH SPACE"), .shown(" by train.")]
        ])
}

@MainActor @Test func changesThatDoNotReadAreShownAsTheyCame() {
    let card = ActRig().card(skillQuestion(changes: #"[{"new":"Go by train."}]"#))
    #expect(card.changes[0].edit.isEmpty)
    #expect(card.named(in: card.changes[0]).map(\.argument.name).contains("changes"))
}

@MainActor @Test func anEditWithACutTextShowsItsTextsSoTheRestCanBeRead() {
    let card = ActRig().card(editQuestion(newTextCut: true))
    #expect(card.changes[0].edit == [])
    #expect(
        card.named(in: card.changes[0]).map(\.argument.name) == [
            "path", "old_text", "new_text", "replace_all",
        ])
}

@MainActor @Test func aFoldersAccessIsShownInTheWordsOfTheButtons() {
    let rig = ActRig()
    let argument = { (name: String, text: String) -> Json in
        .object([
            "name": .string(name),
            "value": .object([
                "source": .string("model"), "text": .string(text), "cut": .bool(false),
                "unseen": .array([]),
            ]),
        ])
    }
    let card = rig.card(
        question([
            "label": .string("asked_for_folder"),
            "arguments": .array([argument("path", "~/Taxes"), argument("access", "change")]),
        ]))
    let shown = card.layout(of: card.changes[0]).short.map(\.argument.value.text)
    #expect(shown == ["~/Taxes", "Read and write"])
}

@MainActor @Test func aChangeIsDrawnByNameOnlyWhereAPartLeavesSomethingOver() {
    let rig = ActRig()
    let bare = rig.card(
        question(["label": .string("asked_for_folder"), "arguments": .array([])]))
    #expect(!bare.drawsByName(bare.changes[0]))
    // Under the harness's own title the tool is named.
    let unknown = rig.card(question(["label": .null, "arguments": .array([])]))
    #expect(unknown.drawsByName(unknown.changes[0]))
}

@MainActor @Test func aChangeToItsOwnPagesSaysInTheTitleWhatWouldBeSo() {
    // The body has only what is so before it, never what would be after.
    let line: Json = .object([
        "text": .string("Gmail asks before it sends."), "source": .string("harness"),
        "unseen": .array([]), "cut": .bool(false),
    ])
    let asked = question([
        "label": .string("changed_lamplighter"),
        "own_change": .object([
            "line": line, "was": .string("Gmail sends by itself."),
            "page": .string("connections"), "id": .string("gmail"),
        ]),
        "arguments": .array([.object(["name": .string("do"), "value": line])]),
    ])
    let card = ActRig().card(asked)
    let after = MarkedText(
        text: "Gmail asks before it sends.", source: .harness, unseen: [], cut: false)
    #expect(card.heading == .asks("Make this change?", target: after))
    #expect(card.drawsByName(card.changes[0]))
}
