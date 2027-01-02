// A skill that a chat on this Mac wrote, sent with a message to a paid model:
// the page says so first, and the press lets every model read it before the
// message goes. Nothing is let out that the page did not tell of.

import LinkRecords
import TestKit
import Testing

@testable import Core

private let trips = SkillName(rawValue: "trip-plans")

private func params(_ line: [String: Json]) -> [String: Json] {
    guard case .object(let params) = line["params"] else { return [:] }
    return params
}

/// Reads the skills and the models, as the page does.
@MainActor private func read(
    isKept: Bool, main: String, _ loader: ReadLoader, _ farEnd: PipeFarEnd
) async {
    async let skills: Void = loader.open(Calls.skillList, SkillListParams())
    let list = SkillListReturns(
        skills: [madeUpSkill("trip-plans", keptHere: isKept), madeUpSkill("tea-notes")],
        rev: Rev(rawValue: "rev-1"), atPos: 1)
    await farEnd.write(resultLine(callNumber(await sentCall(farEnd, "skill.list")), list))
    await skills
    async let models: Void = loader.open(Calls.modelList, ModelListParams())
    await farEnd.write(
        resultLine(
            callNumber(await sentCall(farEnd, "model.list")),
            ModelsMadeUp.models([ModelsMadeUp.paid, ModelsMadeUp.local], main: main)))
    await models
}

/// Answers the press that lets every model read the skill.
private func lets(out skill: String, _ farEnd: PipeFarEnd) async {
    let call = await sentCall(farEnd)
    #expect(call["method"] == .string("skill.let_out"))
    #expect(params(call)["name"] == .string(skill))
    await farEnd.write(
        resultLine(callNumber(call), SkillLetOutReturns(skill: madeUpSkill(skill), atPos: 2)))
}

private let sentMessage = SessionSendReturns(
    message: ItemId(rawValue: "m2"), kept: false, atPos: 101)

private let started = SessionStartReturns(
    session: MadeUp.session("made-up-new"), message: ItemId(rawValue: "made-up-message"),
    kept: false, atPos: 4)

@MainActor @Test(.timeLimit(.minutes(1)))
func aSkillOfThisMacIsLetOutBeforeTheMessageThatSendsIt() async {
    let rig = LinkChatRig()
    let farEnd = await rig.connect()
    await read(isKept: true, main: "paid", rig.source.loader, farEnd)
    rig.chat.pick(SkillName(rawValue: "tea-notes"))
    #expect(rig.chat.sendsOut == nil)
    rig.chat.pick(trips)
    #expect(
        rig.chat.sendsOut.map(said)
            == "“trip-plans” will be sent to the paid model's company.")
    rig.chat.draft = "Plan the made-up trip"
    async let sent: Void = rig.chat.send()
    await lets(out: "trip-plans", farEnd)
    let send = await sentCall(farEnd)
    #expect(send["method"] == .string("session.send"))
    #expect(params(send)["skill"] == .string("trip-plans"))
    #expect(params(send)["send_out"] == .bool(true))
    await farEnd.write(resultLine(callNumber(send), sentMessage))
    await sent
}

@MainActor
@Test(.timeLimit(.minutes(1)), arguments: [(true, "local"), (false, "paid")])
func aSkillThatDoesNotLeaveThisMacIsSentAsItIs(isKept: Bool, main: String) async {
    let rig = LinkChatRig()
    let farEnd = await rig.connect()
    await read(isKept: isKept, main: main, rig.source.loader, farEnd)
    rig.chat.pick(trips)
    #expect(rig.chat.sendsOut == nil)
    rig.chat.draft = "Plan the made-up trip"
    async let sent: Void = rig.chat.send()
    let send = await sentCall(farEnd)
    #expect(send["method"] == .string("session.send"))
    #expect(params(send)["send_out"] == nil)
    await farEnd.write(resultLine(callNumber(send), sentMessage))
    await sent
}

@MainActor @Test(.timeLimit(.minutes(1)))
func aSkillThatWasNotLetOutComesBackWithTheServicesReason() async {
    let rig = LinkChatRig()
    let farEnd = await rig.connect()
    await read(isKept: true, main: "paid", rig.source.loader, farEnd)
    rig.chat.pick(trips)
    rig.chat.draft = "Plan the made-up trip"
    async let sent: Void = rig.chat.send()
    let letOut = await sentCall(farEnd, "skill.let_out")
    await farEnd.write(refusalLine(callNumber(letOut), madeUpRefusal("bad_skill", kind: .denied)))
    let send = await sentCall(farEnd, "session.send")
    await farEnd.write(refusalLine(callNumber(send), madeUpRefusal("goes_out", kind: .denied)))
    await sent
    #expect(rig.chat.draft == "Plan the made-up trip" && rig.chat.pickedSkill == trips)
    #expect(rig.chat.sends?.refused != nil)
}

@MainActor @Test(.timeLimit(.minutes(1)))
func aNewChatLetsOutTheSkillItsPageToldOf() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let start = HomeStart(acts: rig.runner, navigation: Navigation())
    start.pick(trips)
    start.draft = "Plan the made-up trip"
    async let sent: Void = start.send(sendOut: true, lettingOut: trips)
    await lets(out: "trip-plans", farEnd)
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("session.start"))
    #expect(params(line)["skill"] == .string("trip-plans"))
    await farEnd.write(resultLine(callNumber(line), started))
    await sent
}

@MainActor @Test(.timeLimit(.minutes(1)), arguments: [true, false])
func theBoxOnASkillsPageLetsItOutOnlyAfterSayingSo(said: Bool) async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let start = PageChatStart(
        on: .skill(trips), acts: rig.runner, navigation: Navigation())
    start.draft = "Plan the made-up trip"
    async let sent: Void = start.send(sendOut: said)
    if said { await lets(out: "trip-plans", farEnd) }
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("session.start"))
    #expect((params(line)["send_out"] ?? .null) == (said ? .bool(true) : .null))
    await farEnd.write(resultLine(callNumber(line), started))
    await sent
}

@MainActor @Test(.timeLimit(.minutes(1)), arguments: [true, false])
func theBoxOnASkillsPageSaysThatItIsSent(isKept: Bool) async {
    let rig = LinkChatRig()
    let farEnd = await rig.connect()
    let loader = rig.source.loader
    await read(isKept: isKept, main: "paid", loader, farEnd)
    async let opened: Void = loader.open(Calls.skillGet, SkillGetParams(name: trips))
    let answer = SkillGetReturns(
        skill: madeUpSkill("trip-plans", keptHere: isKept), text: modelText("Flights first."),
        files: [], websites: [], versions: [], atPos: 1)
    await farEnd.write(resultLine(callNumber(await sentCall(farEnd, "skill.get")), answer))
    await opened
    #expect(
        loader.sendsOut(.skill(trips)).map(said)
            == (isKept ? "This skill will be sent to the paid model's company." : nil))
}

@MainActor @Test(.timeLimit(.minutes(1)))
func aChangedMessageLetsOutTheSkillItWasSentWith() async throws {
    let rig = try EditRig()
    let farEnd = await rig.connect(["link", "sessions", "models", "skills"])
    await read(isKept: true, main: "paid", rig.source.loader, farEnd)
    try rig.holds(
        [
            messageJSON("m3", "Plan a made-up trip", run: "r3", skill: "trip-plans"),
            replyJSON("y3", run: "r3"),
        ], at: 101)
    rig.chat.change(ItemId(rawValue: "m3"))
    #expect(
        rig.chat.changeSendsOut.map(said)
            == "“trip-plans” will be sent to the paid model's company.")
    rig.chat.edit?.text = "Plan two made-up trips"
    async let sent: Void = rig.chat.sendChange()
    await lets(out: "trip-plans", farEnd)
    let send = await sentCall(farEnd)
    #expect(send["method"] == .string("session.send"))
    #expect(params(send)["replaces"] == .string("m3"))
    await farEnd.write(resultLine(callNumber(send), sentMessage))
    await sent
}
