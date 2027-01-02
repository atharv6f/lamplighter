// Starting a chat from the home page: the draft goes as the first message,
// and the new chat opens once it is saved. A draft that did
// not go stays, one saved though its run cannot start empties the box, an
// empty one sends nothing, and the reader has no act. A start of another
// kind gets the new chat once, before it opens. A skill picked from the list
// a "/" opens goes with the first message, and repositories picked make it a
// chat that works in them.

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

@MainActor @Test(.timeLimit(.minutes(1))) func theDraftStartsAChatAndOpensIt() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let navigation = Navigation()
    let start = HomeStart(acts: rig.runner, navigation: navigation)
    start.draft = "Plan the made-up trip"
    start.model = "local"
    async let sent: Void = start.send(sendOut: false)
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("session.start"))
    #expect(params(line)["model"] == .string("local"))
    #expect(params(line)["text"] == .string("Plan the made-up trip"))
    #expect((params(line)["send_out"] ?? .null) == .null)
    await farEnd.write(resultLine(callNumber(line), started))
    await sent
    #expect(navigation.current == .chat(SessionId(rawValue: "made-up-new")))
    #expect(start.draft.isEmpty)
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
    async let sent: Void = start.send(sendOut: false)
    let line = await sentCall(farEnd)
    #expect(params(line)["skill"] == .string("tea-notes"))
    await farEnd.write(resultLine(callNumber(line), started))
    await sent
    #expect(start.pickedSkill == nil)
}

private let startedInRepos = CodeStartReturns(
    session: MadeUp.session("made-up-new"), message: ItemId(rawValue: "made-up-message"), atPos: 4)

@MainActor @Test(.timeLimit(.minutes(1))) func repositoriesPickedAreWhatTheChatWorksIn() async {
    let rig = ActRig(capabilities: ["link", "sessions", "coding"])
    let farEnd = await rig.link.connect()
    let navigation = Navigation()
    let start = HomeStart(acts: rig.runner, navigation: navigation)
    for repo in ["made-up/site", "made-up/notes", "made-up/other", "made-up/other"] {
        start.pickOrLetGo(repo: repo)
    }
    start.pick(SkillName(rawValue: "tea-notes"))
    start.draft = "Fix the made-up test"
    start.mode = .ask
    start.model = "local"
    async let sent: Void = start.send(sendOut: false)
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("code.start"))
    #expect(params(line)["repos"] == .array([.string("made-up/site"), .string("made-up/notes")]))
    #expect(params(line)["text"] == .string("Fix the made-up test"))
    #expect(params(line)["mode"] == .string("ask"))
    #expect(params(line)["skill"] == .string("tea-notes"))
    #expect(params(line)["model"] == .string("local"))
    #expect(start.isSending && start.pressedForCode)
    await farEnd.write(resultLine(callNumber(line), startedInRepos))
    await sent
    #expect(navigation.current == .chat(SessionId(rawValue: "made-up-new")))
    #expect(start.draft.isEmpty)
    #expect(start.repos.isEmpty)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aRefusedStartInRepositoriesKeepsThemPicked() async {
    let rig = ActRig(capabilities: ["link", "sessions", "coding"])
    let farEnd = await rig.link.connect()
    let start = HomeStart(acts: rig.runner, navigation: Navigation())
    start.pickOrLetGo(repo: "made-up/site")
    start.draft = "Fix the made-up test"
    async let sent: Void = start.send(sendOut: false)
    let line = await sentCall(farEnd)
    await farEnd.write(
        refusalLine(callNumber(line), madeUpRefusal("no_such_repo", kind: .invalidInput)))
    await sent
    #expect(start.draft == "Fix the made-up test")
    #expect(start.repos == ["made-up/site"])
    // With none picked any more, the same words start a chat like any other,
    // and the page says what came of that one.
    start.pickOrLetGo(repo: "made-up/site")
    async let again: Void = start.send(sendOut: false)
    let second = await sentCall(farEnd)
    #expect(second["method"] == .string("session.start"))
    #expect(!start.pressedForCode)
    await farEnd.write(resultLine(callNumber(second), started))
    await again
}

@MainActor @Test func aChatTakesOnlySoManyRepositoriesAndOnlyListedOnes() {
    let start = HomeStart(acts: nil, navigation: Navigation())
    let names = (0...mostRepos).map { "made-up/repo-\($0)" }
    for name in names { start.pickOrLetGo(repo: name) }
    #expect(start.repos == Array(names.dropLast()))
    // GitHub does not list all of them any more.
    start.keepOnly(listed: ["made-up/repo-3", "made-up/repo-0", "made-up/new"])
    #expect(start.repos == ["made-up/repo-0", "made-up/repo-3"])
    // A start of another kind works in none.
    start.choose("made-up.start")
    #expect(start.repos.isEmpty)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aRefusedStartKeepsTheDraftAndStaysHome() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let navigation = Navigation()
    let start = HomeStart(acts: rig.runner, navigation: navigation)
    start.draft = "Plan the made-up trip"
    async let sent: Void = start.send(sendOut: false)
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
        async let sent: Void = start.send(sendOut: false)
        let line = await sentCall(farEnd)
        // The chat and its message are saved; only its run ends at once.
        let refused = madeUpRefusal(reason, kind: kind, effect: .done)
        await farEnd.write(refusalLine(callNumber(line), refused))
        await sent
        #expect(start.draft.isEmpty, "a second press would start a second chat: \(reason)")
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
    await start.send(sendOut: false)
    #expect(start.control?.state == .ready)
    #expect(await rig.link.nextIsOnlyARead(farEnd))
}

@MainActor @Test func theReaderHasNoActToStartAChat() async {
    let start = HomeStart(acts: nil, navigation: Navigation())
    start.draft = "Plan the made-up trip"
    #expect(start.control == nil)
    await start.send(sendOut: false)
    #expect(start.draft == "Plan the made-up trip")
}

@MainActor @Test(.timeLimit(.minutes(1))) func aChallengedStartOpensTheChatOnceConfirmed() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let navigation = Navigation()
    let start = HomeStart(acts: rig.runner, navigation: navigation)
    start.draft = "Plan the made-up trip"
    async let sent: Void = start.send(sendOut: false)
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
    async let sent: Void = start.send(sendOut: false)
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
    async let sent: Void = start.send(sendOut: false)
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
    async let sent: Void = start.send(sendOut: false)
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
    async let sent: Void = start.send(sendOut: false)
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

/// The home page's composer as the page makes it each time it is opened.
@MainActor private func homeStart(_ rig: ActRig, _ navigation: Navigation) -> HomeStart {
    HomeStart(acts: rig.runner, navigation: navigation, unsent: rig.runner.newChat)
}

@MainActor @Test func aFirstMessageLeftUnsentIsThereWithWhatWasChosenForIt() {
    let rig = ActRig()
    let navigation = Navigation()
    let left = homeStart(rig, navigation)
    left.draft = "A made-up message"
    left.model = "local"
    left.mode = .ask
    left.pickOrLetGo(repo: "made-up/repo")
    left.leave()

    let again = homeStart(rig, navigation)
    #expect(again.draft == "A made-up message")
    #expect(again.model == "local" && again.mode == .ask)
    #expect(again.repos == ["made-up/repo"])
    #expect(again.attachments != nil && again.attachments === left.attachments)

    // With no words left, the next new chat starts plain.
    again.draft = " "
    again.leave()
    let plain = homeStart(rig, navigation)
    #expect(plain.draft.isEmpty && plain.model == nil && plain.mode == nil)
    #expect(plain.repos.isEmpty)
}

@MainActor @Test func anExampleTheOwnerChangedIsHeldAsTheirMessage() {
    let rig = ActRig()
    let navigation = Navigation()
    func openExample() -> HomeStart {
        navigation.openHome(writing: "A made-up example")
        return homeStart(rig, navigation)
    }
    // One left as it was is nobody's message, and one they cleared is none.
    openExample().leave()
    #expect(homeStart(rig, navigation).draft.isEmpty)
    let cleared = openExample()
    cleared.draft = ""
    cleared.model = "local"
    cleared.leave()
    #expect(homeStart(rig, navigation).model == nil)

    let changed = openExample()
    changed.draft += ", and more"
    changed.model = "local"
    let images = changed.attachments
    changed.leave()
    #expect(changed.draft == "A made-up example, and more")
    #expect(homeStart(rig, navigation).draft == "A made-up example, and more")
    #expect(homeStart(rig, navigation).model == "local")
    #expect(images != nil && homeStart(rig, navigation).attachments === images)

    // A message that waits already stays.
    let another = openExample()
    another.draft = "Something else"
    another.leave()
    #expect(homeStart(rig, navigation).draft == "A made-up example, and more")
}

@MainActor @Test func wordsTheHomePageIsOpenedWithLeaveTheUnsentMessageAlone() {
    let rig = ActRig()
    let navigation = Navigation()
    homeStart(rig, navigation).draft = "A made-up message"
    navigation.openHome(writing: "A made-up example")
    let example = homeStart(rig, navigation)
    #expect(example.draft == "A made-up example")
    navigation.openHome(choosing: "made-up-start")
    #expect(homeStart(rig, navigation).draft.isEmpty)
    navigation.openTop(.home)
    #expect(homeStart(rig, navigation).draft == "A made-up message")
}

@MainActor @Test(.timeLimit(.minutes(1)))
func aFirstMessageOnItsWayIsNotSentFromAPageOpenedMeanwhile()
    async
{
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let navigation = Navigation()
    let start = homeStart(rig, navigation)
    start.draft = "Plan the made-up trip"
    async let sent: Void = start.send(sendOut: false)
    let line = await sentCall(farEnd)
    let meanwhile = homeStart(rig, navigation)
    #expect(meanwhile.draft == "Plan the made-up trip")
    #expect(!meanwhile.hasMessage)
    await farEnd.write(resultLine(callNumber(line), started))
    await sent
    #expect(meanwhile.draft.isEmpty)
    meanwhile.draft = "Another made-up message"
    #expect(meanwhile.hasMessage)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aChangedExampleOnItsWayIsNotHeldToBeSentAgain() async
{
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let navigation = Navigation()
    navigation.openHome(writing: "A made-up example")
    let example = homeStart(rig, navigation)
    example.draft += ", and more"
    async let sent: Void = example.send(sendOut: false)
    let line = await sentCall(farEnd)
    example.leave()
    #expect(homeStart(rig, navigation).draft.isEmpty)
    await farEnd.write(resultLine(callNumber(line), started))
    await sent
}

@MainActor @Test(.timeLimit(.minutes(1)))
func aFirstMessageBeforeAModelIsChosenWaitsInTheBoxForIt() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let start = HomeStart(
        acts: rig.runner, navigation: Navigation(), unsent: rig.runner.newChat)
    start.draft = "Plan the made-up trip"
    async let sent: Void = start.send(sendOut: false)
    let line = await sentCall(farEnd)
    await farEnd.write(
        refusalLine(callNumber(line), madeUpRefusal("no_model", kind: .invalidInput)))
    await sent
    let after = start.control.flatMap {
        startAfter($0.state, canTryAgain: $0.canTryAgain, proofNotPossible: $0.proofNotPossible)
    }
    #expect(after?.needsModel == true)
    // The owner goes to the models and comes back.
    start.leave()
    let again = HomeStart(
        acts: rig.runner, navigation: Navigation(), unsent: rig.runner.newChat)
    #expect(again.draft == "Plan the made-up trip")
    #expect(again.hasMessage)
}
