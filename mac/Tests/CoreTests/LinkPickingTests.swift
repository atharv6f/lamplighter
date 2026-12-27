// Linking a chat, a job or a saved fact in a message: when the list an "@" opens is
// open, what Return picks from it, what a copied link becomes, and what goes
// with the message. A private thing makes a new chat private and waits in an
// ordinary one.

import Foundation
import LinkRecords
import TestKit
import Testing

@testable import Core

func madeUpChoice(
    _ id: String, _ title: String, kind: LinkedKind = .chat, isPrivate: Bool = false
) -> LinkChoice {
    LinkChoice(
        thingKind: kind, id: id, link: "lamplighter://\(kind.rawValue)/\(id)", title: title,
        at: Time(text: "2026-12-09T09:00:00Z")!, private: isPrivate)
}

private let trip = madeUpChoice("trip", "Trip to Porto")
private let tea = madeUpChoice("m-0123456789ab", "Tea is green", kind: .fact)
private let secret = madeUpChoice("secret", "A made-up secret", isPrivate: true)

private func params(_ line: [String: Json]) -> [String: Json] {
    guard case .object(let params) = line["params"] else { return [:] }
    return params
}

@MainActor private func makeStart(
    _ rig: ActRig? = nil, navigation: Navigation = Navigation()
) -> HomeStart {
    HomeStart(acts: rig?.runner, navigation: navigation)
}

@Test func theListOpensOnAnAtSignThatStartsTheLastWords() {
    #expect(linkPickQuery("@") == "")
    #expect(linkPickQuery("What did we say in @bri") == "bri")
    #expect(linkPickQuery("Look\n@Trip to Por") == "Trip to Por")
    #expect(linkPickQuery("@one two three four five") == "one two three four five")
    #expect(linkPickQuery("@one two three four five six") == nil)
    #expect(linkPickQuery("@ bri") == nil)
    #expect(linkPickQuery("@bri\nand") == nil)
    #expect(linkPickQuery("sam@example.com") == nil)
    #expect(linkPickQuery("bri") == nil)
}

@MainActor @Test func returnPicksTheHighlightedThingAndTheWordsLeaveTheDraft() {
    let start = makeStart()
    start.draft = "Pay in @tr"
    #expect(start.typedAfterAt == "tr")
    // Until the service answered, Return is the list's and picks nothing.
    #expect(start.returnPicks)
    start.pickHighlighted()
    #expect(start.draft == "Pay in @tr")
    start.links.offer([trip, tea], for: "tr")
    start.links.moveHighlight(by: 1)
    start.links.moveHighlight(by: 1)
    #expect(start.links.highlighted == 1)
    start.pickHighlighted()
    #expect(start.draft == "Pay in ")
    #expect(start.links.all.map(\.id) == ["lamplighter://fact/m-0123456789ab"])
    #expect(!start.returnPicks)
}

@MainActor @Test func whatFittedFewerLettersIsShownButNotPicked() {
    let start = makeStart()
    start.links.offer([trip], for: "t")
    start.draft = "@te"
    #expect(start.links.shown == [trip])
    start.pickHighlighted()
    #expect(start.links.all.isEmpty)
    // Nothing fits, so Return sends as it does with no list.
    start.links.offer([], for: "te")
    #expect(!start.returnPicks)
    start.links.listGone()
    #expect(start.links.shown.isEmpty)
}

@MainActor @Test func aClosedListOpensAgainOnceTheOwnerTypesOn() {
    let start = makeStart()
    start.draft = "@tr"
    start.closeLinkList()
    #expect(start.typedAfterAt == nil)
    start.draft = "@tri"
    #expect(start.typedAfterAt == "tri")
}

@MainActor @Test func anAtSignInTheMiddleOpensTheListAndOnlyItsWordsLeave() {
    let start = makeStart()
    start.draft = "Pay \u{1F4B7} in @tr now \u{1F4B7}"
    start.links.typed(leaving: 6)
    #expect(start.typedAfterAt == "tr")
    start.pick(trip)
    // One of the two spaces around it goes with it.
    #expect(start.draft == "Pay \u{1F4B7} in now \u{1F4B7}")
    #expect(start.links.afterCursor == 5)
    #expect(start.links.all.map(\.id) == [trip.link])
}

@MainActor @Test func whatStandsAroundAPickedNameStaysAsItWas() {
    let start = makeStart()
    start.draft = "@tr look"
    start.links.typed(leaving: 5)
    start.pick(trip)
    #expect(start.draft == "look")
    start.draft = "See @tr, then go"
    start.links.typed(leaving: 9)
    start.pick(trip)
    #expect(start.draft == "See , then go")
}

@MainActor @Test func theCursorPassingAnAtSignOpensNoListUntilTheOwnerTypes() {
    let start = makeStart()
    start.draft = "Ask @tri now"
    start.links.moved(leaving: 5)
    #expect(start.typedAfterAt == nil)
    #expect(!start.returnPicks)
    start.draft = "Ask @trip now"
    start.links.typed(leaving: 4)
    #expect(start.typedAfterAt == "trip")
    // AppKit tells of the cursor at each letter too, where it already is.
    start.links.moved(leaving: 4)
    #expect(start.typedAfterAt == "trip")
}

@MainActor @Test func aClosedListOpensForAnAtSignSomewhereElse() {
    let start = makeStart()
    start.draft = "Pay @"
    start.closeLinkList()
    #expect(start.typedAfterAt == nil)
    start.draft = "@Pay @"
    start.links.typed(leaving: 5)
    #expect(start.typedAfterAt == "")
}

@MainActor @Test func theAppWritesWhereTheCursorIs() {
    let start = makeStart()
    start.draft = "Pay in full"
    start.links.moved(leaving: 5)
    start.openLinkList()
    #expect(start.draft == "Pay in @ full")
    #expect(start.typedAfterAt == "")
    #expect(start.links.afterCursor == 5)
    start.write("tr")
    #expect(start.draft == "Pay in @tr full")
}

@MainActor @Test func theNextMessageStartsWithTheCursorAtItsEndAndNoListClosed() {
    let start = makeStart()
    start.draft = "Pay @ now"
    start.links.typed(leaving: 4)
    start.closeLinkList()
    start.links.moved(leaving: 3)
    _ = start.links.take()
    start.draft = "Pay @"
    #expect(start.links.afterCursor == 0)
    #expect(start.typedAfterAt == "")
}

@MainActor @Test func theAddButtonOpensTheListAfterWhatIsWritten() {
    let start = makeStart()
    start.openLinkList()
    #expect(start.draft == "@")
    start.draft = "Pay in"
    start.openLinkList()
    #expect(start.draft == "Pay in @")
    #expect(start.typedAfterAt == "")
}

@MainActor @Test func aThingIsLinkedOnceAndNoMoreThanAMessageHolds() {
    let links = DraftLinks()
    links.add(DraftLink(trip))
    links.add(DraftLink(trip))
    #expect(links.all.count == 1)
    for number in 1...Limits.messageLinks {
        links.add(DraftLink(madeUpChoice("chat-\(number)", "Made up")))
    }
    #expect(links.all.count == Limits.messageLinks)
    #expect(links.tooMany)
    links.remove("lamplighter://chat/trip")
    #expect(!links.tooMany)
    #expect(links.all.count == Limits.messageLinks - 1)
}

@Test func theListsReadGivesNothingOnceItFailed() {
    #expect(linksOffered(.loading) == nil)
    #expect(linksOffered(.failed(.noAnswer)) == [])
    #expect(linksOffered(.loaded(LinkFindReturns(choices: [trip], atPos: 1))) == [trip])
}

@Test func onlyATextThatIsALinkAndNothingElseIsOne() {
    #expect(copiedLink(" lamplighter://chat/trip\n") == "lamplighter://chat/trip")
    #expect(copiedLink("See lamplighter://chat/trip") == nil)
    #expect(copiedLink("https://example.com") == nil)
}

private let started = SessionStartReturns(
    session: MadeUp.session("made-up-new"), message: ItemId(rawValue: "made-up-message"),
    kept: false, atPos: 4)

@MainActor @Test(.timeLimit(.minutes(1))) func aLinkedPrivateThingStartsAPrivateChat() async {
    let rig = ActRig()
    let farEnd = await rig.link.connect()
    let start = makeStart(rig)
    #expect(!start.hasMessage)
    start.pick(secret)
    #expect(start.isPrivate)
    start.isPrivate = false
    #expect(start.isPrivate)
    // A link alone is a message.
    #expect(start.hasMessage)
    async let sent: Void = start.send()
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("session.start"))
    #expect(params(line)["private"] == .bool(true))
    #expect(params(line)["links"] == .array([.string("lamplighter://chat/secret")]))
    await farEnd.write(resultLine(callNumber(line), started))
    await sent
    #expect(start.links.all.isEmpty)
    #expect(!start.isPrivate)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aChatInRepositoriesTakesLinksToo() async {
    let rig = ActRig(capabilities: ["link", "sessions", "coding"])
    let farEnd = await rig.link.connect()
    let start = makeStart(rig)
    start.pickOrLetGo(repo: "made-up/site")
    start.pick(tea)
    start.draft = "Fix it"
    async let sent: Void = start.send()
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("code.start"))
    #expect(params(line)["links"] == .array([.string("lamplighter://fact/m-0123456789ab")]))
    await farEnd.write(refusalLine(callNumber(line), madeUpRefusal("no_such", kind: .invalidInput)))
    await sent
    // Not taken, so it is still there.
    #expect(start.links.all.count == 1)
}

@MainActor @Test func useInANewChatOpensHomeWithTheChatLinked() {
    let navigation = Navigation()
    navigation.openTop(.memory)
    navigation.openHome(linking: trip)
    #expect(navigation.current == .home)
    #expect(makeStart(navigation: navigation).links.all.map(\.thing.title) == ["Trip to Porto"])
    // Given once: the next page starts with none.
    #expect(makeStart(navigation: navigation).links.all.isEmpty)
    navigation.openHome(linking: trip)
    navigation.openTop(.home)
    #expect(makeStart(navigation: navigation).links.all.isEmpty)
}

@MainActor @Test func aNewChatOpensWithALinkAndWordsAboutIt() {
    let navigation = Navigation()
    navigation.openHome(linking: trip, writing: LinksWords.aJobReadsIt)
    let start = makeStart(navigation: navigation)
    #expect(start.links.all.map(\.thing.title) == ["Trip to Porto"])
    #expect(start.draft == LinksWords.aJobReadsIt.text)
}

@MainActor @Test func aNewChatsLinksStayWithWhatIsWritten() {
    let written = NewChatDraft(attachments: nil)
    #expect(!written.isWritten)
    let other = NewChatDraft(attachments: nil)
    other.links.add(DraftLink(trip))
    #expect(other.isWritten)
    written.take(from: other)
    #expect(written.links.all.count == 1)
    written.empty()
    #expect(written.links.all.isEmpty)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aCopiedLinkBecomesWhatItNames() async {
    let rig = ActRig(capabilities: ["link", "sessions", "links"])
    let farEnd = await rig.link.connect()
    let start = makeStart(rig)
    async let linked = start.link(copied: trip.link, asking: rig.link.loader)
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("link.find"))
    #expect(params(line)["words"] == .string(trip.link))
    #expect(params(line)["session"] == nil || params(line)["session"] == .null)
    await farEnd.write(
        resultLine(callNumber(line), LinkFindReturns(choices: [trip], atPos: 1)))
    #expect(await linked)
    #expect(start.links.all.map(\.id) == [trip.link])
    async let nothing = start.link(copied: "lamplighter://chat/gone", asking: rig.link.loader)
    let second = await sentCall(farEnd)
    await farEnd.write(resultLine(callNumber(second), LinkFindReturns(choices: [], atPos: 1)))
    #expect(await !nothing)
    #expect(start.links.all.count == 1)
}

/// An open chat on a source whose service the test plays.
@MainActor private final class LinkChatRig {
    let transport = PipeTransport(listeningOn: [loaderSocket])
    let clock = HandClock(startingAt: Date(timeIntervalSince1970: 1_796_854_504))
    let source: Source
    let chat: OpenChat

    init(isPrivate: Bool = false) {
        source = Source(
            role: LinkRole(rawValue: "service"), transport: transport, clock: clock,
            log: LogList(), appVersion: "0.0.1")
        let runner = ActRunner(
            client: source.client, ids: CountingIds(), clock: clock, log: LogList(),
            presence: ScriptedPresence(), signer: KeysInMemory(), maySend: { _ in true })
        source.store.applyRead(
            SessionGetReturns(
                session: MadeUp.session("s1", with: ["private": .bool(isPrivate)]), atPos: 1))
        chat = OpenChat(session: SessionId(rawValue: "s1"), source: source, acts: runner)
    }

    func connect() async -> PipeFarEnd {
        async let connecting = source.client.connect(path: loaderSocket)
        let farEnd = await transport.nextFarEnd()
        let hello = await sentCall(farEnd)
        await farEnd.write(
            resultLine(callNumber(hello), MadeUp.hello(["link", "sessions", "links"])))
        _ = await connecting
        return farEnd
    }
}

@MainActor @Test func anOrdinaryChatHoldsAMessageThatLinksSomethingPrivate() {
    let ordinary = LinkChatRig()
    ordinary.chat.pick(secret)
    #expect(ordinary.chat.hasDraft)
    #expect(ordinary.chat.waitsForPrivate)
    #expect(!ordinary.chat.canSend)
    ordinary.chat.links.remove(secret.link)
    ordinary.chat.pick(trip)
    #expect(ordinary.chat.canSend)
    let hidden = LinkChatRig(isPrivate: true)
    hidden.chat.pick(secret)
    #expect(!hidden.chat.waitsForPrivate)
    #expect(hidden.chat.canSend)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aMessageGoesWithItsLinksAndARefusalGivesThemBack()
    async
{
    let rig = LinkChatRig()
    let farEnd = await rig.connect()
    rig.chat.pick(trip)
    rig.chat.draft = "Look"
    async let sent: Void = rig.chat.send()
    let line = await sentCall(farEnd)
    #expect(params(line)["links"] == .array([.string(trip.link)]))
    #expect(rig.chat.links.all.isEmpty)
    await farEnd.write(
        refusalLine(callNumber(line), madeUpRefusal("private_thing", kind: .invalidInput)))
    await sent
    #expect(rig.chat.links.all.map(\.id) == [trip.link])
    #expect(rig.chat.draft == "Look")
}

@MainActor @Test(.timeLimit(.minutes(1))) func aChatIsNotLinkedInItselfByItsCopiedLink() async {
    let rig = LinkChatRig()
    let farEnd = await rig.connect()
    async let linked = rig.chat.link(copied: "lamplighter://chat/s1", asking: rig.source.loader)
    let line = await sentCall(farEnd)
    await farEnd.write(
        resultLine(
            callNumber(line), LinkFindReturns(choices: [madeUpChoice("s1", "This")], atPos: 1)))
    #expect(await !linked)
    #expect(rig.chat.links.all.isEmpty)
}

@MainActor @Test func aChangedMessageKeepsItsLinksButThoseTakenOut() throws {
    let sent = MessageLink(thingKind: .chat, id: "trip", title: "Trip to Porto")
    let fact = MessageLink(thingKind: .fact, id: "m-0123456789ab", title: "Tea is green")
    let message: Item = try chatRecord(messageJSON("m1", "", links: [sent, fact]))
    guard case .message(let item) = message else {
        Issue.record("not a message")
        return
    }
    let edit = MessageEdit(item, since: nil)
    #expect(edit.links.map(\.thing) == [sent, fact])
    #expect(edit.canSend)
    edit.remove(link: "lamplighter://chat/trip")
    #expect(edit.links.map(\.thing) == [fact])
    edit.remove(link: "lamplighter://fact/m-0123456789ab")
    #expect(!edit.canSend)
    #expect(MessageRow(saved: item, ahead: nil).links == [sent, fact])
}
