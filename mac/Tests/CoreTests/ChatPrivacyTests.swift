// The Private switch as it is pressed: a model first where private chats
// have none, a card before it is turned off, and a paid model asked only
// once the chat is no longer private.

import LinkRecords
import TestKit
import Testing

@testable import Core

@MainActor private final class PrivacyRig {
    let acts = ActRig(capabilities: ["link", "models", "sessions", "chat_privacy"])
    lazy var privacy = ChatPrivacy(
        session: SessionId(rawValue: "s1"), acts: acts.runner, loader: acts.link.loader,
        offer: { [acts] in acts.link.loader.privateOffer })

    /// Connects, with the models read as the chat's page reads them.
    func connect(_ models: ModelListReturns) async -> PipeFarEnd {
        let farEnd = await acts.link.connect()
        async let opened: Void = acts.link.loader.open(Calls.modelList, ModelListParams())
        await answer(await sentCall(farEnd), models, on: farEnd)
        await opened
        return farEnd
    }

    func answer(_ line: [String: Json], _ answer: some Encodable, on farEnd: PipeFarEnd) async {
        await farEnd.write(resultLine(callNumber(line), answer))
    }

    /// Reads what is found on this Mac.
    func finds(_ model: String, on farEnd: PipeFarEnd) async {
        let found = AppOnThisMac(
            app: .ollama, state: .ready,
            models: [AppModel(name: model, label: model, canDelete: false)])
        async let opened: Void = acts.link.loader.open(Calls.modelOnApps, ModelOnAppsParams())
        await answer(
            await sentCall(farEnd),
            ModelOnAppsReturns(apps: [found], rev: ModelsMadeUp.rev, atPos: 2), on: farEnd)
        await opened
    }
}

private let ready = ModelsMadeUp.models(
    [ModelsMadeUp.paid, ModelsMadeUp.local], main: "paid", forPrivate: "local")
private let noneSet = ModelsMadeUp.models([ModelsMadeUp.paid], main: "paid")
private let turned = SessionSetPrivateReturns(session: MadeUp.session("s1"), atPos: 5)

private func params(_ line: [String: Json]) -> [String: Json] {
    guard case .object(let params) = line["params"] else { return [:] }
    return params
}

@MainActor @Test(.timeLimit(.minutes(1))) func turningItOnSendsTheOneAct() async {
    let rig = PrivacyRig()
    let farEnd = await rig.connect(ready)
    async let pressed: Void = rig.privacy.turnOn()
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("session.set_private"))
    #expect(params(line)["session"] == .string("s1"))
    #expect(params(line)["private"] == .bool(true))
    await rig.answer(line, turned, on: farEnd)
    await pressed
    #expect(rig.privacy.set?.state == .done)
    #expect(rig.privacy.ready.uses.last == nil)
}

@MainActor @Test(.timeLimit(.minutes(1))) func privateChatsGetAModelBeforeItGoesOn() async {
    let rig = PrivacyRig()
    let farEnd = await rig.connect(noneSet)
    await rig.finds("found", on: farEnd)
    async let pressed: Void = rig.privacy.turnOn()
    let first = await sentCall(farEnd)
    #expect(first["method"] == .string("model.assign_from_app"))
    #expect(params(first)["use"] == .string("private"))
    #expect(params(first)["name"] == .string("found"))
    await rig.answer(first, ModelAssignFromAppReturns(model: "new", atPos: 4), on: farEnd)
    let second = await sentCall(farEnd)
    #expect(second["method"] == .string("session.set_private"))
    await rig.answer(second, turned, on: farEnd)
    await pressed
    // The page sees the same change, and does not turn it on twice.
    #expect(!rig.privacy.ready.takeReady())
}

@MainActor @Test(.timeLimit(.minutes(1))) func aModelTheServiceRefusedLeavesTheChatAsItIs() async {
    let rig = PrivacyRig()
    let farEnd = await rig.connect(noneSet)
    await rig.finds("found", on: farEnd)
    async let pressed: Void = rig.privacy.turnOn()
    let first = await sentCall(farEnd)
    await farEnd.write(
        refusalLine(callNumber(first), madeUpRefusal("changed_since_shown", kind: .conflict)))
    await pressed
    #expect(rig.privacy.set?.state == .ready)
    #expect(!rig.privacy.ready.takeReady())
    // The press is over: a model picked later turns nothing on.
    rig.privacy.ready.uses.flipList(of: .private)
    async let picked: Void = rig.privacy.ready.pick(.onThisMac(.ollama, "other"))
    await rig.answer(
        await sentCall(farEnd), ModelAssignFromAppReturns(model: "new", atPos: 4), on: farEnd)
    await picked
    #expect(rig.privacy.ready.uses.isGiven)
    #expect(!rig.privacy.ready.takeReady())
}

@MainActor @Test(.timeLimit(.minutes(1))) func withNoModelOnThisMacNothingIsSent() async {
    let rig = PrivacyRig()
    _ = await rig.connect(noneSet)
    // The last one may have been deleted since the switch was drawn.
    #expect(await !rig.privacy.ready.makeReady())
}

@MainActor @Test(.timeLimit(.minutes(1))) func pickingAnotherModelTurnsNothingOn() async {
    let rig = PrivacyRig()
    let farEnd = await rig.connect(ready)
    rig.privacy.ready.uses.flipList(of: .private)
    async let pressed: Void = rig.privacy.ready.pick(.onThisMac(.ollama, "other"))
    let line = await sentCall(farEnd)
    #expect(params(line)["use"] == .string("private"))
    #expect(params(line)["rev"] == .string("made-up-models-rev"))
    await rig.answer(line, ModelAssignFromAppReturns(model: "new", atPos: 4), on: farEnd)
    await pressed
    #expect(rig.privacy.ready.uses.isGiven)
    await rig.privacy.modelGiven()
    #expect(rig.privacy.set?.state == .ready)
}

@MainActor @Test(.timeLimit(.minutes(1))) func turningItOffAsksFirst() async {
    let rig = PrivacyRig()
    let farEnd = await rig.connect(ready)
    await rig.privacy.pressOff()
    #expect(rig.privacy.isAsking)
    #expect(rig.privacy.set?.state == .ready)
    rig.privacy.keep()
    #expect(!rig.privacy.isAsking)
    #expect(rig.privacy.set?.state == .ready)
    rig.privacy.askToTurnOff()
    async let pressed: Void = rig.privacy.turnOff()
    let line = await sentCall(farEnd)
    #expect(params(line)["private"] == .bool(false))
    #expect(!rig.privacy.isAsking)
    await rig.answer(line, turned, on: farEnd)
    await pressed
}

@MainActor @Test(.timeLimit(.minutes(1))) func turningItOffAsksNothingWhereNoPaidModelIs() async {
    let rig = PrivacyRig()
    let farEnd = await rig.connect(ModelsMadeUp.models([ModelsMadeUp.local], main: "local"))
    async let pressed: Void = rig.privacy.pressOff()
    let line = await sentCall(farEnd)
    #expect(params(line)["private"] == .bool(false))
    await rig.answer(line, turned, on: farEnd)
    await pressed
    #expect(!rig.privacy.isAsking)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aPaidModelIsAskedOnceTheChatIsNotPrivate() async {
    let rig = PrivacyRig()
    let farEnd = await rig.connect(ready)
    async let pressed: Void = rig.privacy.usePaidModel(for: RunId(rawValue: "r1"))
    let off = await sentCall(farEnd)
    #expect(off["method"] == .string("session.set_private"))
    #expect(params(off)["private"] == .bool(false))
    await rig.answer(off, turned, on: farEnd)
    let again = await sentCall(farEnd)
    #expect(again["method"] == .string("run.again"))
    #expect(params(again)["run"] == .string("r1"))
    #expect(params(again)["on_this_mac"] == nil)
    await rig.answer(
        again, RunAgainReturns(session: SessionId(rawValue: "s1"), atPos: 6), on: farEnd)
    await pressed
}

@MainActor @Test(.timeLimit(.minutes(1))) func aChatThatStaysPrivateIsNotAskedAgain() async {
    let rig = PrivacyRig()
    let farEnd = await rig.connect(ready)
    async let pressed: Void = rig.privacy.usePaidModel(for: RunId(rawValue: "r1"))
    let off = await sentCall(farEnd)
    await farEnd.write(refusalLine(callNumber(off), madeUpRefusal("run_open", kind: .conflict)))
    await pressed
    #expect(rig.privacy.again?.state == .ready)
}
