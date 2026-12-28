// The line under a search that passed over things kept on this Mac, and the
// line in the box of a page whose thing is one of them.

import LinkRecords
import TestKit
import Testing

@testable import Core

private func thing(_ kind: LeftOutKind, _ id: String, _ title: String) -> LeftOutThing {
    LeftOutThing(
        kind: kind, id: id,
        title: MarkedText(text: title, source: .you, unseen: [], cut: false))
}

private let papers = thing(.chat, "papers", "Tax papers")
private let notes = thing(.chat, "notes", "Evening notes")
private let tea = thing(.fact, "m-0123456789ab", "Tea is green")

private func search(_ id: String, _ left: [LeftOutThing]?) -> StepItem {
    let words = MarkedText(text: "Made up", source: .harness, unseen: [], cut: false)
    return StepItem(
        id: ItemId(rawValue: id), run: RunId(rawValue: "r1"),
        at: Time(text: "2026-12-09T14:15:04Z")!, step: 1, tool: "search_chats",
        label: "searched_chats", actionClass: .read, outward: false, decision: .allow,
        rule: "made-up", ruleReason: words, state: .done, readOutside: false, flagged: false,
        leftOut: left)
}

/// A chat whose next message can be written, with no service to send it to.
@MainActor private func openChat() -> OpenChat {
    let clock = HandClock(startingAt: .distantPast)
    let source = Source(
        role: LinkRole(rawValue: "service"), transport: PipeTransport(listeningOn: []),
        clock: clock, log: LogList(), appVersion: "0.0.1")
    let acts = ActRunner(
        client: source.client, ids: CountingIds(), clock: clock, log: LogList(),
        presence: ScriptedPresence(), signer: KeysInMemory(), maySend: { _ in true })
    return OpenChat(session: SessionId(rawValue: "s1"), source: source, acts: acts)
}

@Test func whatSearchesLeftOutIsCountedOnceByItsKind() throws {
    let left = try #require(LeftOut([search("a", [papers, tea]), search("b", [papers, notes])]))
    #expect(left.words == "Left out: 2 chats and 1 memory on this Mac")
    #expect(left.things == [papers, tea, notes])
    #expect(LeftOut([search("a", [tea])])?.words == "Left out: 1 memory on this Mac")
    #expect(LeftOut([search("a", nil), search("b", [])]) == nil)
}

@Test func thatThereAreMoreFilesThanAreNamedIsSaid() {
    let files = (1...100).map { thing(.file, "/made-up/\($0).txt", "\($0).txt") }
    #expect(LeftOut([search("a", files)])?.words == "Left out: 100 or more files on this Mac")
    let few = Array(files.prefix(99))
    #expect(LeftOut([search("a", few)])?.words == "Left out: 99 files on this Mac")
    #expect(LeftOut([search("a", [files[0]])])?.words == "Left out: 1 file on this Mac")
}

@Test func theLineStandsUnderTheStepsThatLeftThemOut() throws {
    let row = workRow([search("a", [papers])], endings: [:], thought: [:], atWork: false)
    let left = try #require(LeftOut([search("a", [papers])]))
    #expect(row?.notes == [.leftOut(left)])
}

@Test func oneLeftOutBecomesALinkThatIsKeptOnThisMac() {
    let link = DraftLink(tea)
    #expect(link?.id == "lamplighter://fact/m-0123456789ab" && link?.isKept == true)
    #expect(DraftLink(papers)?.id == "lamplighter://chat/papers")
    #expect(DraftLink(thing(.artifact, "a-1", "Picnic plan"))?.id == "lamplighter://artifact/a-1")
}

@MainActor
@Test(arguments: [
    ("", "shop/list.txt", "shop/list.txt "),
    ("Sum up", "list.txt", "Sum up list.txt "),
    ("Look in ", "shop/.git/", "Look in shop/.git/ "),
    ("Read", "draft", "Read the file draft "),
    ("Improve my draft.", "draft", "Improve my draft. the file draft "),
    ("", ".env", ".env "),
])
func aFileLeftOutIsLetInByItsNameInTheBox(typed: String, name: String, becomes: String) {
    let chat = openChat()
    chat.draft = typed
    let file = thing(.file, "/made-up/\(name)", name)
    #expect(chat.canUse(file))
    chat.use(file)
    #expect(chat.draft == becomes && chat.links.all.isEmpty)
    #expect(!chat.canUse(file))
}

@MainActor @Test func aThingLeftOutThatCanBeLinkedIsLinkedOnce() {
    let chat = openChat()
    #expect(chat.canUse(papers))
    chat.use(papers)
    #expect(chat.links.all.map(\.id) == ["lamplighter://chat/papers"])
    #expect(!chat.canUse(papers) && chat.draft.isEmpty)
    #expect(!chat.canUse(thing(LeftOutKind(rawValue: "made-up"), "x", "X")))
}

@MainActor @Test(.timeLimit(.minutes(1)), arguments: [true, false])
func theBoxOfAFactsPageSaysWhenThatFactIsSentToAPaidModel(isKept: Bool) async throws {
    let rig = ActRig(capabilities: ["link", "models", "sessions", "memory"])
    let farEnd = await rig.link.connect()
    let loader = rig.link.loader
    let page = PageThing.fact(MemoryId(rawValue: "m-tea"))
    async let models: Void = loader.open(Calls.modelList, ModelListParams())
    await farEnd.write(
        resultLine(
            callNumber(await sentCall(farEnd)),
            ModelsMadeUp.models([ModelsMadeUp.paid, ModelsMadeUp.local], main: "paid")))
    await models
    // Not known yet, so nothing is said and the service would refuse.
    #expect(loader.sendsOut(page) == nil)
    let read = MemoryGetParams(memory: MemoryId(rawValue: "m-tea"))
    async let fact: Void = loader.open(Calls.memoryGet, read)
    await farEnd.write(
        resultLine(
            callNumber(await sentCall(farEnd)),
            MemoryGetReturns(
                fact: memoryFact("m-tea", isPrivate: isKept), chatDeleted: false, usedIn: [],
                atPos: 3)))
    await fact
    #expect(
        loader.sendsOut(page).map(said)
            == (isKept ? "This memory will be sent to the paid model's company." : nil))
    #expect(loader.sendsOut(.skill(SkillName(rawValue: "trip-plan"))) == nil)
}
