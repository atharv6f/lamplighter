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

@Test func whatSearchesLeftOutIsCountedOnceByItsKind() throws {
    let left = try #require(LeftOut([search("a", [papers, tea]), search("b", [papers, notes])]))
    #expect(left.words == "Left out: 2 chats and 1 memory on this Mac")
    #expect(left.things == [papers, tea, notes])
    #expect(LeftOut([search("a", [tea])])?.words == "Left out: 1 memory on this Mac")
    #expect(LeftOut([search("a", nil), search("b", [])]) == nil)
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
    // A message links no artifact, so it is only named.
    #expect(DraftLink(thing(.artifact, "a-1", "Picnic plan")) == nil)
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
