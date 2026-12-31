// "Try again" under the newest answer: which answers offer it, what each way
// sends, the yes before more leaves this Mac than did, and a refusal, which
// leaves the answer where it is.

import LinkRecords
import TestKit
import Testing

@testable import Core

private let message = ItemId(rawValue: "m1")

@MainActor private func line(
    items: [String], state: String = "idle", newest: String = "r1", trigger: String = "message"
) throws -> RunLine? {
    let store = try chatStore(
        session: sessionJSON(state: state, run: newest), items: items,
        runs: [runJSON(trigger: trigger, fields: endedDone)])
    return runLineOf(shownRows(store))
}

@MainActor @Test func onlyTheNewestAnswerOfAChatAtRestIsTriedAgain() throws {
    let asked = [messageJSON("m1", "Tea?"), replyJSON("y1")]
    #expect(try line(items: asked)?.tryAgain == message)
    #expect(try line(items: asked, state: "working")?.tryAgain == nil)
    #expect(try line(items: asked, newest: "r2")?.tryAgain == nil)
    // A job's result is never taken out of its chat.
    #expect(try line(items: asked, trigger: "job")?.tryAgain == nil)
}

@MainActor @Test func aRunWithNoAnswerOrASecondMessageIsNotTriedAgain() throws {
    #expect(try line(items: [messageJSON("m1", "Tea?")])?.tryAgain == nil)
    // Sent again, the first message would go without the second.
    let joined = [messageJSON("m1", "Tea?"), messageJSON("m2", "With milk"), replyJSON("y1")]
    #expect(try line(items: joined)?.tryAgain == nil)
}

private func totals(_ models: String, tookOver: String? = nil) -> String {
    let taker = tookOver.map { #", "took_over": "\#($0)""# } ?? ""
    return #"""
        , "totals": {"steps": 1, "tool_calls": 0, "tokens_in": 1, "tokens_out": 1,
         "cost_at_least": 0, "models": \#(models), "moved_up": false, "skills": []\#(taker)}
        """#
}

private func before(_ fields: String) throws -> AnswerBefore {
    let sources = ModelSources(
        models: ModelsMadeUp.models(
            [ModelsMadeUp.paid, ModelsMadeUp.local], main: "local"),
        providers: [], apps: nil, downloads: [], tests: [])
    return sources.before(
        try chatRecord(runJSON(fields: endedDone + fields)), in: try chatRecord(sessionJSON()))
}

@Test func anAnswerIsThoughtOverOneStepLongerWhereItsModelCan() throws {
    let byPaid = totals(#"["paid"]"#)
    #expect(try before(byPaid + #", "thinking": "normal""#).longer == .deep)
    #expect(try before(byPaid + #", "thinking": "deep""#).longer == .max)
    #expect(try before(byPaid + #", "thinking": "max""#).longer == nil)
    // The model that gave this one has no levels.
    #expect(try before(totals(#"["local"]"#)).longer == nil)
}

@Test func theModelThatAnsweredAnswersAgain() throws {
    #expect(try before(totals(#"["paid"]"#)).model == "paid")
    // The chat's own needs no naming, and one that only took over, or is gone
    // from the settings, is not asked for.
    #expect(try before(totals(#"["local"]"#)).model == nil)
    #expect(try before(totals(#"["paid"]"#, tookOver: "paid")).model == nil)
    #expect(try before(totals(#"["gone"]"#)).model == nil)
}

@MainActor private func menu(thinking: Thinking?, longer: Thinking?) throws -> AnswerAgain {
    AnswerAgain(
        run: RunId(rawValue: "r1"),
        message: MessageEdit(try chatRecord(messageJSON("m1", "Tea?")), since: nil),
        before: AnswerBefore(thinking: thinking, answers: .short, model: "paid", longer: longer))
}

@MainActor @Test func eachWayChangesOneThingAndKeepsTheRestAsItWas() throws {
    let again = try menu(thinking: .normal, longer: .deep)
    #expect(again.ways == [.longer(.deep), .shorter, .explained])
    #expect(
        again.once(.longer(.deep)) == AnswerOnce(model: "paid", thinking: .deep, answers: .short))
    #expect(again.once(.shorter) == AnswerOnce(model: "paid", thinking: .normal, answers: .short))
    #expect(
        again.once(.explained) == AnswerOnce(model: "paid", thinking: .normal, answers: .explain))
    #expect(again.once(.by("local")) == AnswerOnce(model: "local", answers: .short))
    #expect(try menu(thinking: .max, longer: nil).ways == [.shorter, .explained])
}

/// A chat with its models read, and the menu open under its newest answer.
@MainActor private func opened(isPrivate: Bool = false, main: String = "paid") async throws -> (
    EditRig, PipeFarEnd
) {
    let rig = try EditRig()
    let farEnd = await rig.connect(["link", "sessions", "models", "links"])
    async let models: Void = rig.source.loader.open(Calls.modelList, ModelListParams())
    await farEnd.write(
        resultLine(
            callNumber(await sentCall(farEnd)),
            ModelsMadeUp.models([ModelsMadeUp.paid, ModelsMadeUp.local], main: main)))
    await models
    rig.source.store.applyRead(
        SessionGetReturns(
            session: try chatRecord(sessionJSON(isPrivate: isPrivate, run: "r2")), atPos: 102))
    rig.chat.openAgain(try #require(rig.state?.rows.last?.runLine))
    return (rig, farEnd)
}

extension ChatRow {
    fileprivate var runLine: RunLine? { if case .runLine(let line) = self { line } else { nil } }
}

private func params(_ call: [String: Json]) -> [String: Json] {
    if case .object(let params) = call["params"] { params } else { [:] }
}

@MainActor @Test(.timeLimit(.minutes(1))) func theSameMessageGoesAgainInItsOwnPlace() async throws {
    let (rig, farEnd) = try await opened()
    async let sent: Void = rig.chat.tryAgain(.shorter)
    let call = await sentCall(farEnd, "session.send")
    #expect(params(call)["text"] == .string("Milk\u{a0}or oat?"))
    #expect(params(call)["replaces"] == .string("m2"))
    #expect(params(call)["images"] == .array([.string("made-up-photo")]))
    #expect(params(call)["files"] == .array([.string("made-up-paper")]))
    #expect(params(call)["once"] == .object(["answers": .string("short")]))
    #expect(params(call)["send_out"] == nil)
    // The old answer goes at once.
    #expect(rig.shown.last == "message:sending:1")
    await farEnd.write(
        resultLine(
            callNumber(call),
            SessionSendReturns(message: ItemId(rawValue: "m3"), kept: false, atPos: 101)))
    await sent
    #expect(rig.chat.again == nil)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aRefusalLeavesTheAnswerAndSaysWhyInTheMenu()
    async throws
{
    let (rig, farEnd) = try await opened()
    let before = rig.shown
    async let sent: Void = rig.chat.tryAgain(.explained)
    let call = await sentCall(farEnd, "session.send")
    await farEnd.write(refusalLine(callNumber(call), madeUpRefusal("cap_reached", kind: .denied)))
    await sent
    #expect(rig.shown == before)
    #expect(rig.chat.again?.refusal?.text == "made-up words" && rig.chat.again?.isSending == false)
    #expect(rig.chat.sends?.refused == nil && rig.chat.draft == "")
}

@MainActor @Test(.timeLimit(.minutes(1))) func aChatOnThisMacGoesToAPaidModelOnlyAfterAYes()
    async throws
{
    let (rig, farEnd) = try await opened(isPrivate: true, main: "local")
    await rig.chat.tryAgain(.by("paid"))
    let asked = rig.chat.again?.asked?.sends
    #expect(asked?.isWholeChat == true && asked?.paid.model == RecordText("Made-Up Paid 2"))
    #expect(rig.chat.sends?.sends.isEmpty == true)
    // A no brings the ways back, and sends nothing.
    rig.chat.again?.takeBack()
    await rig.chat.sendOutAgain()
    #expect(rig.chat.again?.asked == nil && rig.chat.sends?.sends.isEmpty == true)

    await rig.chat.tryAgain(.by("paid"))
    async let sent: Void = rig.chat.sendOutAgain()
    let call = await sentCall(farEnd, "session.send")
    #expect(params(call)["send_out"] == .bool(true))
    #expect(
        params(call)["once"] == .object(["model": .string("paid"), "answers": .string("normal")]))
    await farEnd.write(refusalLine(callNumber(call), madeUpRefusal("run_open", kind: .conflict)))
    await sent
    // The next press asks again.
    #expect(rig.chat.again?.asked == nil)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aYesIsOnlyForTheModelTheMenuNamed() async throws {
    let (rig, farEnd) = try await opened(isPrivate: true, main: "local")
    await rig.chat.tryAgain(.by("paid"))
    // The name stands for another model by now.
    let moved = Model(
        name: "paid", label: "Made-Up Paid 3", onThisMac: false, priced: true, keySet: true,
        thinking: [])
    async let models: Void = rig.source.loader.tryAgain(Calls.modelList, ModelListParams())
    await farEnd.write(
        resultLine(
            callNumber(await sentCall(farEnd, "model.list")),
            ModelsMadeUp.models([moved, ModelsMadeUp.local], main: "local")))
    await models
    await rig.chat.sendOutAgain()
    #expect(rig.chat.sends?.sends.isEmpty == true)
    #expect(rig.chat.again?.asked?.sends.paid.model == RecordText("Made-Up Paid 3"))
}

@MainActor @Test(.timeLimit(.minutes(1))) func anotherModelOnThisMacAsksNothing() async throws {
    let (rig, farEnd) = try await opened(isPrivate: true, main: "local")
    async let sent: Void = rig.chat.tryAgain(.by("local"))
    let call = await sentCall(farEnd, "session.send")
    #expect(params(call)["send_out"] == nil)
    await farEnd.write(refusalLine(callNumber(call), madeUpRefusal("run_open", kind: .conflict)))
    await sent
}

@MainActor @Test(.timeLimit(.minutes(1))) func aMessageOpenToBeChangedKeepsTheMenuShut()
    async throws
{
    let (rig, _) = try await opened()
    #expect(rig.chat.again != nil)
    rig.chat.change(message)
    #expect(rig.chat.again == nil)
    rig.chat.openAgain(try #require(rig.state?.rows.last?.runLine))
    #expect(rig.chat.again == nil && rig.chat.edit != nil)
}

@MainActor @Test(.timeLimit(.minutes(1))) func goingToAnotherVersionShutsTheMenu() async throws {
    let (rig, _) = try await opened()
    rig.chat.show(version: message)
    #expect(rig.chat.again == nil)
}
