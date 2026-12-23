// Starting a chat from the home page: the draft goes as the first message,
// private or not, and the new chat opens once it is saved. A draft that did
// not go stays, one saved though its run cannot start empties the box, an
// empty one sends nothing, and the reader has no act. A start of another
// kind gets the new chat once, before it opens. A skill picked from the list
// a "/" opens goes with the first message.

import Foundation
import LinkRecords
import TestKit
import Testing

@testable import Core

private let started = SessionStartReturns(
    session: MadeUp.session("made-up-new"), message: ItemId(rawValue: "made-up-message"),
    kept: false, atPos: 4)

private func params(_ line: [String: Json]) -> [String: Json] {
    guard case .object(let params) = line["params"] else { return [:] }
    return params
}

@MainActor @Test(.timeLimit(.minutes(1))) func theDraftStartsAPrivateChatAndOpensIt() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let navigation = Navigation()
    let start = HomeStart(acts: rig.runner, navigation: navigation)
    start.draft = "Plan the made-up trip"
    start.isPrivate = true
    start.model = "local"
    async let sent: Void = start.send()
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("session.start"))
    #expect(params(line)["model"] == .string("local"))
    #expect(params(line)["text"] == .string("Plan the made-up trip"))
    #expect(params(line)["private"] == .bool(true))
    await farEnd.write(resultLine(callNumber(line), started))
    await sent
    #expect(navigation.current == .chat(SessionId(rawValue: "made-up-new")))
    #expect(start.draft.isEmpty)
    #expect(!start.isPrivate)
    #expect(start.model == nil)
}

@MainActor @Test func aModelNotYetInTheSettingsHoldsTheMessage() {
    let start = HomeStart(acts: nil, navigation: Navigation())
    start.draft = "Plan the made-up trip"
    #expect(start.hasMessage)
    start.waitsForModel = true
    #expect(!start.hasMessage)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aSkillPickedOnTheHomePageGoesWithTheFirstMessage()
    async
{
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let start = HomeStart(acts: rig.runner, navigation: Navigation())
    start.draft = "/tea"
    #expect(skillPickQuery(start.draft) == "tea")
    start.pick(SkillName(rawValue: "tea-notes"))
    // The "/" and the word leave the box; nothing is sent.
    #expect(start.draft.isEmpty)
    #expect(await rig.link.nextIsOnlyARead(farEnd))
    start.draft = "Plan the made-up tasting"
    async let sent: Void = start.send()
    let line = await sentCall(farEnd)
    #expect(params(line)["skill"] == .string("tea-notes"))
    await farEnd.write(resultLine(callNumber(line), started))
    await sent
    #expect(start.pickedSkill == nil)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aRefusedStartKeepsTheDraftAndStaysHome() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let navigation = Navigation()
    let start = HomeStart(acts: rig.runner, navigation: navigation)
    start.draft = "Plan the made-up trip"
    async let sent: Void = start.send()
    let line = await sentCall(farEnd)
    let refused = madeUpRefusal("bad_request", kind: .invalidInput)
    await farEnd.write(refusalLine(callNumber(line), refused))
    await sent
    #expect(navigation.current == .home)
    #expect(start.draft == "Plan the made-up trip")
}

@MainActor @Test(.timeLimit(.minutes(1))) func aStartSavedThoughItsRunCannotStartEmptiesTheBox()
    async
{
    for (reason, kind) in [("cap_reached", FailureKind.denied), ("local_model_down", .unavailable)]
    {
        let rig = ActRig()
        let farEnd = await rig.link.connect()
        let navigation = Navigation()
        let start = HomeStart(acts: rig.runner, navigation: navigation)
        start.draft = "Plan the made-up trip"
        start.isPrivate = true
        async let sent: Void = start.send()
        let line = await sentCall(farEnd)
        // The chat and its message are saved; only its run ends at once.
        let refused = madeUpRefusal(reason, kind: kind, effect: .done)
        await farEnd.write(refusalLine(callNumber(line), refused))
        await sent
        #expect(start.draft.isEmpty, "a second press would start a second chat: \(reason)")
        #expect(!start.isPrivate)
        #expect(!start.hasMessage)
        // The refusal names no chat, so the page stays, its line saying why.
        #expect(navigation.current == .home)
    }
}

@MainActor @Test(.timeLimit(.minutes(1))) func aDraftOfOnlySpacesSendsNothing() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let start = HomeStart(acts: rig.runner, navigation: Navigation())
    start.draft = "  \n "
    #expect(!start.hasMessage)
    await start.send()
    #expect(start.control?.state == .ready)
    #expect(await rig.link.nextIsOnlyARead(farEnd))
}

@MainActor @Test func theReaderHasNoActToStartAChat() async {
    let start = HomeStart(acts: nil, navigation: Navigation())
    start.draft = "Plan the made-up trip"
    #expect(start.control == nil)
    await start.send()
    #expect(start.draft == "Plan the made-up trip")
}

@MainActor @Test(.timeLimit(.minutes(1))) func aChallengedStartOpensTheChatOnceConfirmed() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let navigation = Navigation()
    let start = HomeStart(acts: rig.runner, navigation: navigation)
    start.draft = "Plan the made-up trip"
    async let sent: Void = start.send()
    let first = await sentCall(farEnd)
    await farEnd.write(
        refusalLine(
            callNumber(first),
            madeUpRefusal(
                "confirmation_needed", kind: .needsUser, challenge: madeUpChallenge(.press))))
    await sent
    #expect(navigation.current == .home)
    #expect(start.draft == "Plan the made-up trip")
    guard let card = start.control?.card else {
        Issue.record("no card")
        return
    }
    await rig.arm(card)
    async let confirmed: Void = start.confirm()
    let second = await sentCall(farEnd)
    await farEnd.write(resultLine(callNumber(second), started))
    await confirmed
    #expect(navigation.current == .chat(SessionId(rawValue: "made-up-new")))
    #expect(start.draft.isEmpty)
}

@MainActor @Test(.timeLimit(.minutes(1))) func theChosenModeGoesWithTheStartAndIsForgottenAfter()
    async
{
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let start = HomeStart(acts: rig.runner, navigation: Navigation())
    start.draft = "Plan the made-up trip"
    start.mode = .readOnly
    async let sent: Void = start.send()
    let line = await sentCall(farEnd)
    #expect(params(line)["mode"] == .string("read_only"))
    await farEnd.write(resultLine(callNumber(line), started))
    await sent
    #expect(start.mode == nil)
}

@MainActor @Test(.timeLimit(.minutes(1))) func withNoModeChosenTheOwnersDefaultIsLeftToTheService()
    async
{
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let start = HomeStart(acts: rig.runner, navigation: Navigation())
    start.draft = "Plan the made-up trip"
    async let sent: Void = start.send()
    let line = await sentCall(farEnd)
    #expect(params(line)["mode"] == nil)
    await farEnd.write(resultLine(callNumber(line), started))
    await sent
}

@MainActor @Test func aStartOfAnotherKindIsChosenByNameAndLeftAgain() {
    let start = HomeStart(acts: nil, navigation: Navigation())
    #expect(start.chosen == nil)
    start.choose("made-up.start")
    #expect(start.chosen == "made-up.start")
    start.choose(nil)
    #expect(start.chosen == nil)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aChosenStartGetsTheNewChatOnceBeforeItOpens() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let navigation = Navigation()
    let start = HomeStart(acts: rig.runner, navigation: navigation)
    var given: [SessionId] = []
    var openWhenGiven: Route?
    start.choose("made-up.start") { session in
        given.append(session)
        openWhenGiven = navigation.current
    }
    start.draft = "Plan the made-up trip"
    async let sent: Void = start.send()
    let line = await sentCall(farEnd)
    await farEnd.write(resultLine(callNumber(line), started))
    await sent
    #expect(given == [SessionId(rawValue: "made-up-new")])
    #expect(openWhenGiven == .home)
    #expect(navigation.current == .chat(SessionId(rawValue: "made-up-new")))
    // A later press finds the chat started, and does the work no second time.
    await start.confirm()
    #expect(given.count == 1)
}

@MainActor @Test(.timeLimit(.minutes(1))) func goingBackToAPlainChatDropsTheStartsWork() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let start = HomeStart(acts: rig.runner, navigation: Navigation())
    var given: [SessionId] = []
    start.choose("made-up.start") { given.append($0) }
    start.choose(nil)
    start.draft = "Plan the made-up trip"
    async let sent: Void = start.send()
    let line = await sentCall(farEnd)
    await farEnd.write(resultLine(callNumber(line), started))
    await sent
    #expect(given.isEmpty)
}

@MainActor @Test func theHomePageOpensWithTheStartAnotherPageChoseOnce() {
    let navigation = Navigation(top: .skills)
    navigation.openHome(choosing: "made-up.start")
    #expect(navigation.current == .home)
    #expect(HomeStart(acts: nil, navigation: navigation).chosen == "made-up.start")
    #expect(HomeStart(acts: nil, navigation: navigation).chosen == nil)
    // A move before the home page is drawn leaves the next one plain.
    navigation.openHome(choosing: "made-up.start")
    navigation.openTop(.jobs)
    navigation.openTop(.home)
    #expect(HomeStart(acts: nil, navigation: navigation).chosen == nil)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aPlainChatDoesItsWorkOnceStartedAndStaysPlain()
    async
{
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let start = HomeStart(acts: rig.runner, navigation: Navigation())
    var given: [SessionId] = []
    start.doOnceStarted { given.append($0) }
    #expect(start.chosen == nil)
    start.draft = "Plan the made-up trip"
    async let sent: Void = start.send()
    let line = await sentCall(farEnd)
    await farEnd.write(resultLine(callNumber(line), started))
    await sent
    #expect(given == [SessionId(rawValue: "made-up-new")])
}
