// The box at the foot of a page: what the owner sends on the page of a job, a
// fact or a skill starts a chat on that thing and opens it. The app sends only
// what the thing is and its id. On a page that lists them the chat is on
// nothing. A start that is refused keeps what was typed.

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

private func about(_ kind: String, _ id: String) -> Json {
    .object(["about_kind": .string(kind), "id": .string(id)])
}

@MainActor
@Test(
    .timeLimit(.minutes(1)),
    arguments: [
        (PageThing.job(JobId(rawValue: "tea-notes")), "about", about("job", "tea-notes")),
        (.fact(MemoryId(rawValue: "m-0123456789ab")), "about", about("fact", "m-0123456789ab")),
        (.skill(SkillName(rawValue: "trip-plan")), "skill", .string("trip-plan")),
    ])
func aMessageOnAThingsPageStartsAChatOnItAndOpensIt(
    thing: PageThing, field: String, sent value: Json
) async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let navigation = Navigation()
    let start = PageChatStart(on: thing, acts: rig.runner, navigation: navigation)
    start.draft = "Why this one?"
    async let sent: Void = start.send(sendOut: false)
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("session.start"))
    #expect(params(line)["text"] == .string("Why this one?"))
    #expect(params(line)[field] == value)
    #expect(params(line)[field == "about" ? "skill" : "about"] == nil)
    await farEnd.write(resultLine(callNumber(line), started))
    await sent
    #expect(navigation.current == .chat(SessionId(rawValue: "made-up-new")))
    #expect(start.draft.isEmpty)
}

@MainActor @Test(.timeLimit(.minutes(1)), arguments: [true, false])
func aChatOnAThingGoesWithTheYesThePageAskedFor(said: Bool) async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let start = PageChatStart(
        on: .fact(MemoryId(rawValue: "m-tea")), acts: rig.runner, navigation: Navigation())
    start.draft = "Is this still so?"
    async let sent: Void = start.send(sendOut: said)
    let line = await sentCall(farEnd)
    #expect((params(line)["send_out"] ?? .null) == (said ? .bool(true) : .null))
    await farEnd.write(resultLine(callNumber(line), started))
    await sent
}

@MainActor @Test(.timeLimit(.minutes(1)))
func aMessageOnAPageOfAListStartsAPlainChatAndOpensIt() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let navigation = Navigation(top: .memory)
    let start = PageChatStart(on: nil, acts: rig.runner, navigation: navigation)
    start.draft = "Sam's favourite cake is lemon"
    async let sent: Void = start.send(sendOut: false)
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("session.start"))
    #expect(params(line)["text"] == .string("Sam's favourite cake is lemon"))
    #expect(params(line)["about"] == nil && params(line)["skill"] == nil)
    await farEnd.write(resultLine(callNumber(line), started))
    await sent
    #expect(navigation.current == .chat(SessionId(rawValue: "made-up-new")))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aMessageOnAFoldersPageStartsAChatInTheFolder() async
{
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let folder = FolderId(rawValue: "fld_made_up_1")
    let navigation = Navigation(top: .folder(folder))
    let start = PageChatStart(
        on: nil, in: folder, acts: rig.runner, navigation: navigation)
    start.draft = "Plan the made-up release"
    async let sent: Void = start.send(sendOut: false)
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("session.start"))
    #expect(params(line)["folder"] == .string("fld_made_up_1"))
    await farEnd.write(resultLine(callNumber(line), started))
    await sent
    #expect(navigation.trail == [.folder(folder), .chat(SessionId(rawValue: "made-up-new"))])
}

@MainActor @Test(.timeLimit(.minutes(1)))
func aMessageSentWhileAFactIsOpenInItsListIsAboutThatFact() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let start = PageChatStart(on: nil, acts: rig.runner, navigation: Navigation(top: .memory))
    start.thing = .fact(MemoryId(rawValue: "m-0123456789ab"))
    start.draft = "Is this still so?"
    async let sent: Void = start.send(sendOut: false)
    let line = await sentCall(farEnd)
    #expect(params(line)["about"] == about("fact", "m-0123456789ab"))
    await farEnd.write(resultLine(callNumber(line), started))
    await sent
}

@MainActor @Test(.timeLimit(.minutes(1))) func aRefusedStartKeepsWhatWasTypedOnThePage() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let navigation = Navigation()
    let page = navigation.current
    let start = PageChatStart(
        on: .job(JobId(rawValue: "gone")), acts: rig.runner, navigation: navigation)
    start.draft = "Why this one?"
    async let sent: Void = start.send(sendOut: false)
    let line = await sentCall(farEnd)
    await farEnd.write(refusalLine(callNumber(line), madeUpRefusal("no_such", kind: .invalidInput)))
    await sent
    #expect(start.draft == "Why this one?")
    #expect(navigation.current == page)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aRefusedStartThatWasSavedLeavesNothingToSendTwice()
    async
{
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let start = PageChatStart(
        on: .job(JobId(rawValue: "tea-notes")), beginning: "About this: ", acts: rig.runner,
        navigation: Navigation())
    start.draft = "About this: why now?"
    async let sent: Void = start.send(sendOut: false)
    let line = await sentCall(farEnd)
    let refused = madeUpRefusal("local_model_down", kind: .unavailable, effect: .done)
    await farEnd.write(refusalLine(callNumber(line), refused))
    await sent
    #expect(start.draft == "About this: ")
    #expect(!start.maySend)
}

@MainActor @Test(.timeLimit(.minutes(1)), arguments: [("no_model", true), ("no_such", false)])
func wordsNoModelCouldAnswerAreThereAgainWhenTheOwnerComesBack(reason: String, kept: Bool) async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    func open(_ job: String) -> PageChatStart {
        PageChatStart(
            on: .job(JobId(rawValue: job)), beginning: "About this: ", acts: rig.runner,
            navigation: Navigation())
    }
    let start = open("tea-notes")
    start.draft = "About this: why now?"
    async let sent: Void = start.send(sendOut: false)
    let line = await sentCall(farEnd)
    await farEnd.write(refusalLine(callNumber(line), madeUpRefusal(reason, kind: .invalidInput)))
    await sent
    start.leave()
    #expect(rig.runner.holdsUnsent == kept)
    #expect(open("tea-notes").draft == (kept ? "About this: why now?" : "About this: "))
    #expect(open("another").draft == "About this: ")
    // Left without a send, they go as they do from any page.
    open("tea-notes").leave()
    #expect(!rig.runner.holdsUnsent)
}

@MainActor @Test func anEmptyBoxOnAPageHasNothingToSend() {
    let start = PageChatStart(
        on: .job(JobId(rawValue: "tea-notes")), acts: nil, navigation: Navigation())
    start.draft = "  \n"
    #expect(!start.hasMessage)
}

@MainActor @Test func theWordsABoxBeginsWithAreNoMessageByThemselves() {
    let start = PageChatStart(
        on: nil, beginning: "New skill: ", acts: nil, navigation: Navigation())
    #expect(start.draft == "New skill: ")
    #expect(!start.hasMessage)
    start.draft = "New skill:"
    #expect(!start.hasMessage)
    start.draft = "New skill: packing lists by bag"
    #expect(start.hasMessage)
    start.draft = "Which skill packs a bag?"
    #expect(start.hasMessage)
}

/// A source whose service the test plays, for a box whose answers come over it.
@MainActor private final class BoxRig {
    let transport = PipeTransport(listeningOn: [loaderSocket])
    let source: Source
    let runner: ActRunner

    init() {
        let clock = HandClock(startingAt: Date(timeIntervalSince1970: 1_796_854_504))
        source = Source(
            role: LinkRole(rawValue: "service"), transport: transport, clock: clock,
            log: LogList(), appVersion: "0.0.1")
        runner = ActRunner(
            client: source.client, ids: CountingIds(), clock: clock, log: LogList(),
            presence: ScriptedPresence(), signer: KeysInMemory(), maySend: { _ in true })
    }

    func connect() async -> PipeFarEnd {
        async let connecting = source.client.connect(path: loaderSocket)
        let farEnd = await transport.nextFarEnd()
        let hello = await sentCall(farEnd)
        await farEnd.write(resultLine(callNumber(hello), MadeUp.hello(["link", "sessions"])))
        _ = await connecting
        return farEnd
    }
}

/// A box whose answers come over it, with the message it was sent answered by
/// the service.
@MainActor private func answeredHere(_ rig: BoxRig, _ farEnd: PipeFarEnd, _ page: BoxPage) async
    -> (PageChatStart, Navigation, [String: Json])
{
    let navigation = Navigation(top: .connections)
    let start = PageChatStart(
        on: nil, page: page, beginning: "New: ", acts: rig.runner, navigation: navigation,
        answersHere: { OpenChat(session: $0, source: rig.source, acts: rig.runner) })
    start.draft = "What is connected?"
    async let sent: Void = start.send(sendOut: false)
    let line = await sentCall(farEnd)
    await farEnd.write(resultLine(callNumber(line), started))
    await sent
    return (start, navigation, line)
}

@MainActor @Test(.timeLimit(.minutes(1)))
func anAnswerComesOverTheBoxOfThePageAndTheChatKnowsThePage() async {
    let rig = BoxRig()
    let farEnd = await rig.connect()
    let (start, navigation, line) = await answeredHere(rig, farEnd, .connections)
    #expect(params(line)["about"] == about("page", "connections"))
    #expect(start.answer?.session == SessionId(rawValue: "made-up-new"))
    #expect(navigation.trail == [.connections])
    #expect(start.draft.isEmpty)
}

@MainActor @Test(.timeLimit(.minutes(1)))
func whatIsSentWhileAnAnswerIsOpenGoesToItsChat() async {
    let rig = BoxRig()
    let farEnd = await rig.connect()
    let (start, _, _) = await answeredHere(rig, farEnd, .settings)
    start.draft = "And the other one?"
    async let sent: Void = start.send(sendOut: false)
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("session.send"))
    #expect(params(line)["session"] == .string("made-up-new"))
    #expect(params(line)["text"] == .string("And the other one?"))
    await farEnd.write(refusalLine(callNumber(line), madeUpRefusal("no_such", kind: .invalidInput)))
    await sent
    // Nothing was saved, so the words are back in the box.
    #expect(start.draft == "And the other one?")
}

@MainActor @Test(.timeLimit(.minutes(1)))
func aMessageAboutAResultGoesIntoItsChatAndLeavesWhatWaitsThereUnsent() async {
    let rig = BoxRig()
    let farEnd = await rig.connect()
    let night = SessionId(rawValue: "made-up-night")
    let itsPage = OpenChat(session: night, source: rig.source, acts: rig.runner)
    itsPage.draft = "Half a thought"
    let navigation = Navigation(top: .job(JobId(rawValue: "tea-notes")))
    let start = PageChatStart(
        on: .job(JobId(rawValue: "tea-notes")), acts: rig.runner, navigation: navigation,
        answersHere: { OpenChat(session: $0, source: rig.source, acts: rig.runner) })
    start.draft = "Leave out recruiters"
    async let sent: Void = start.send(sendOut: false, to: night)
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("session.send"))
    #expect(params(line)["session"] == .string("made-up-night"))
    #expect(params(line)["text"] == .string("Leave out recruiters"))
    let saved = SessionSendReturns(message: ItemId(rawValue: "m1"), kept: false, atPos: 4)
    await farEnd.write(resultLine(callNumber(line), saved))
    await sent
    #expect(start.answer?.session == night && start.draft.isEmpty)
    #expect(navigation.trail == [.job(JobId(rawValue: "tea-notes"))])
    #expect(itsPage.draft == "Half a thought")
}

@MainActor @Test(.timeLimit(.minutes(1)))
func aClosedAnswerLeavesTheBoxAsItBeganAndTheNextMessageStartsAnotherChat() async {
    let rig = BoxRig()
    let farEnd = await rig.connect()
    let (start, navigation, _) = await answeredHere(rig, farEnd, .skills)
    start.closeAnswer()
    #expect(start.answer == nil && start.draft == "New: ")
    #expect(navigation.trail == [.connections])
    start.draft = "What else?"
    async let sent: Void = start.send(sendOut: false)
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("session.start"))
    await farEnd.write(resultLine(callNumber(line), started))
    await sent
}

@MainActor @Test(.timeLimit(.minutes(1))) func anAnswerOpensAsItsChat() async {
    let rig = BoxRig()
    let farEnd = await rig.connect()
    let (start, navigation, _) = await answeredHere(rig, farEnd, .deleted)
    start.openAnswer()
    #expect(start.answer == nil)
    #expect(navigation.trail == [.connections, .chat(SessionId(rawValue: "made-up-new"))])
}

private func row(about: OpenThing) -> MessageRow {
    let message = MessageItem(
        id: ItemId(rawValue: "m1"), at: Time(text: "2026-12-24T09:00:00.000Z")!,
        text: MarkedText(text: "Why this one?", source: .you, unseen: [], cut: false),
        sentFrom: .mac, kept: false, takenBack: false, about: about)
    return MessageRow(saved: message, ahead: nil)
}

@Test func theLineUnderAMessageOpensWhatItIsAbout() {
    let job = row(about: OpenThing(aboutKind: .job, id: "tea-notes"))
    #expect(job.about?.page == .job(JobId(rawValue: "tea-notes")))
    let fact = row(about: OpenThing(aboutKind: .fact, id: "m-0123456789ab"))
    #expect(fact.about?.page == .memoryFact(MemoryId(rawValue: "m-0123456789ab")))
}

@Test func aMessageAboutAThingThisAppDoesNotKnowHasNoLine() {
    let later = OpenThing(aboutKind: AboutKind(rawValue: "made_up_kind"), id: "x")
    #expect(row(about: later).about == nil)
}
