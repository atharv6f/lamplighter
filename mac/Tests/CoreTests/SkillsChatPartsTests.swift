// The skills' parts in a chat: the list a "/" opens over the composer and
// the pick it hands to the next message, and a new skill on a question's
// card.

import Foundation
import LinkRecords
import TestKit
import Testing

@testable import Core

private func params(_ line: [String: Json]) -> [String: Json] {
    guard case .object(let params) = line["params"] else { return [:] }
    return params
}

@Test func theListOpensOnASlashAndOneWordOnly() {
    #expect(skillPickQuery("/") == "")
    #expect(skillPickQuery("/inv") == "inv")
    #expect(skillPickQuery("/inv more words") == nil)
    #expect(skillPickQuery("fix /inv") == nil)
    #expect(skillPickQuery("") == nil)
}

@Test func theListOffersSkillsInUseNamesStartingWithTheWordFirst() {
    let skills = [
        madeUpSkill("weekly-summary"),
        madeUpSkill("trip-plans", state: .suggested, candidate: "cfg-trip"),
        madeUpSkill("meeting-notes"),
        madeUpSkill("notes-for-invoices"),
        madeUpSkill("invoice-names"),
    ]
    #expect(
        skillsToPick(skills, typed: "").map(\.name.rawValue) == [
            "weekly-summary", "meeting-notes", "notes-for-invoices", "invoice-names",
        ])
    #expect(
        skillsToPick(skills, typed: "Notes").map(\.name.rawValue) == [
            "notes-for-invoices", "meeting-notes",
        ])
    #expect(skillsToPick([madeUpSkill("meeting-notes", on: false)], typed: "").isEmpty)
    let many = (1...9).map { madeUpSkill("skill-\($0)") }
    #expect(skillsToPick(many, typed: "").count == 6)
}

/// A message box that a skill can be picked in, and what was picked.
@MainActor private final class BoxForASkill: SkillPicking {
    var draft = "/inv"
    var pickedSkill: SkillName?

    func pick(_ skill: SkillName) { pickedSkill = skill }
}

@MainActor @Test func returnPicksTheHighlightedSkillAndIsTheBoxsWhenNoneFits() throws {
    let box = BoxForASkill()
    let rows = skillsToPick(
        [madeUpSkill("invoice-names"), madeUpSkill("invoice-dates")], typed: "inv")
    let press = try #require(skillsReturn(.shown(rows), highlighted: 1, picking: box))
    press()
    #expect(box.pickedSkill?.rawValue == "invoice-dates")
    #expect(skillsReturn(.shown([]), highlighted: 0, picking: box) == nil)
    // So it does nothing once the rows got fewer under the highlight.
    box.pickedSkill = nil
    let late = try #require(skillsReturn(.shown(rows), highlighted: 2, picking: box))
    late()
    #expect(box.pickedSkill == nil)
    // While the skills are read, Return neither sends the message nor picks.
    let early = try #require(skillsReturn(.loading, highlighted: 0, picking: box))
    early()
    #expect(box.pickedSkill == nil)
}

/// An open chat on a source whose service the test plays.
@MainActor private final class ChatRig {
    let transport = PipeTransport(listeningOn: [loaderSocket])
    let clock = HandClock(startingAt: Date(timeIntervalSince1970: 1_796_854_504))
    let source: Source
    let chat: OpenChat

    init() {
        source = Source(
            role: LinkRole(rawValue: "service"), transport: transport, clock: clock,
            log: LogList(), appVersion: "0.0.1")
        let runner = ActRunner(
            client: source.client, ids: CountingIds(), clock: clock, log: LogList(),
            presence: ScriptedPresence(), signer: KeysInMemory(), maySend: { _ in true })
        chat = OpenChat(session: SessionId(rawValue: "s1"), source: source, acts: runner)
    }

    func connect() async -> PipeFarEnd {
        async let connecting = source.client.connect(path: loaderSocket)
        let farEnd = await transport.nextFarEnd()
        let hello = await sentCall(farEnd)
        await farEnd.write(
            resultLine(
                callNumber(hello),
                LinkHelloReturns(
                    protocol: 1, minor: 0, role: LinkRole(rawValue: "service"),
                    capabilities: ["link", "sessions", "skills"],
                    limits: LinkLimits(frameBytes: 1_048_576, page: 200, textChars: 16_000),
                    owner: OwnerFacts(phonePaired: false), proofs: [], codeRevision: "made-up")))
        _ = await connecting
        return farEnd
    }

    /// Whether the next line the client sends is a read made now, so
    /// nothing was sent before it.
    func nextIsOnlyARead(_ farEnd: PipeFarEnd) async -> Bool {
        let params = SessionGetParams(session: SessionId(rawValue: "x"))
        async let read = source.client.read(Calls.sessionGet, params) { _ in }
        let call = await sentCall(farEnd)
        await farEnd.write(
            resultLine(
                callNumber(call), SessionGetReturns(session: MadeUp.session("x"), atPos: 1)))
        _ = await read
        return call["method"] == .string("session.get")
    }
}

@MainActor @Test(.timeLimit(.minutes(1)))
func thePickerHandsThePickedSkillToTheSendAndSendsNothingItself() async {
    let rig = ChatRig()
    let farEnd = await rig.connect()
    rig.chat.draft = "/inv"
    rig.chat.pick(SkillName(rawValue: "invoice-names"))
    #expect(rig.chat.pickedSkill == SkillName(rawValue: "invoice-names"))
    #expect(rig.chat.draft == "")
    // The pick sent nothing.
    #expect(await rig.nextIsOnlyARead(farEnd))
    rig.chat.draft = "Name this year's invoices."
    async let sent: Void = rig.chat.send()
    let send = await sentCall(farEnd)
    #expect(send["method"] == .string("session.send"))
    #expect(params(send)["skill"] == .string("invoice-names"))
    #expect(params(send)["text"] == .string("Name this year's invoices."))
    await farEnd.write(
        resultLine(
            callNumber(send),
            SessionSendReturns(message: ItemId(rawValue: "m2"), kept: false, atPos: 101)))
    await sent
    // The pick went with that message only.
    #expect(rig.chat.pickedSkill == nil)
}

private func skillQuestion(_ text: MarkedText, rule: String = "standing_change") -> Question {
    let question = MadeUp.question("q1", session: "s1")
    return Question(
        id: question.id, session: question.session, run: question.run, step: question.step,
        at: question.at, expiresAt: question.expiresAt, level: question.level,
        accepts: question.accepts, summary: question.summary, tool: "propose_skill",
        label: "proposed_skill", actionClass: question.actionClass,
        arguments: [
            Argument(name: "name", value: modelText("trip-plans")),
            Argument(name: "description", value: modelText("Plans a trip.")),
            Argument(name: "body", value: text),
        ],
        canUndo: true, outward: false,
        rule: rule, ruleReason: question.ruleReason, shown: question.shown,
        askedOn: question.askedOn)
}

@MainActor @Test func aNewSkillsCardSaysWhenItIsUsedAndKeepsItsTextBehindAPress() {
    let came = modelText("Flights first.\n  Then where to stay.")
    let question = skillQuestion(came)
    #expect(question.cardFields == [.skill])
    let body = SkillsCardBody(question: question)
    #expect(body.usedWhen == modelText("Plans a trip."))
    #expect(body.text == came)
    #expect(!body.showsText)
    #expect(body.isWhole)
    #expect(!body.cannotReadWhole)
    // Nothing the body or the heading says is listed again.
    #expect(body.argumentsItShows == ["name", "description", "body"])
}

@MainActor @Test func aNewSkillsTextIsShownAtOnceAfterTextFromOutside() {
    let body = SkillsCardBody(question: skillQuestion(modelText("Flights first.")))
    body.recordChanged(to: skillQuestion(modelText("Trains first."), rule: "tainted_standing"))
    #expect(body.text == modelText("Trains first."))
    #expect(body.showsText)
}

@MainActor @Test func aNewSkillWhoseTextCameCutTakesNoYes() {
    let body = SkillsCardBody(question: skillQuestion(modelText("Flights first.", cut: true)))
    #expect(!body.isWhole)
    #expect(body.cannotReadWhole)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aCommentTakesNoSkillPickedForAMessage()
    async throws
{
    let rig = ChatRig()
    let farEnd = await rig.connect()
    let part = SaidPress(
        part: "p-000000000002", label: "What to bring", words: "bread", before: "", after: "")
    rig.chat.comments.press(part, in: try artifactShown())
    rig.chat.pick(SkillName(rawValue: "made-up-skill"))
    rig.chat.draft = "Shorter"
    async let sent: Void = rig.chat.send()
    let call = await sentCall(farEnd)
    #expect(call["method"] == .string("artifact.comment"))
    #expect(rig.chat.pickedSkill == nil)
    await farEnd.write(refusalLine(callNumber(call), kind: "invalid_input", reason: "no_such"))
    await sent
}
