// The memory page's state: a card for each held fact with the mark it drew,
// the facts in use with who said them and when, the first five and "Show
// all", the search kept to facts, the line that leads to the test, and a
// fact's words kept exactly as they came.

import Foundation
import LinkRecords
import Testing
import Words

@testable import Core

private let offered: Set<String> = ["memory", "memory_test", "manage_sessions"]

private func state(
    _ reads: MemoryReads, showsAll: Bool = false, offered: Set<String> = offered
) -> MemoryState {
    memoryState(reads, showsAll: showsAll, offered: offered, now: memoryNow, zone: memoryZone)
}

private func rows(_ list: MemoryList) -> [MemoryRow] {
    guard case .rows(let rows, _) = list else { return [] }
    return rows
}

private func foot(_ list: MemoryList) -> MemoryListFoot? {
    guard case .rows(_, let under) = list else { return nil }
    return under
}

@Test func aHeldFactIsACardWithItsMarkAndNotARow() {
    let held = memoryFact(
        "m-held", "The landlord's new account ends 4471.", status: .quarantined,
        saidBy: "agent", readOutside: true, made: memoryDaysAgo(4), rev: "rev-held")
    let page = state(
        memoryReads(memoryListRead([memoryPage([held, memoryFact("m-flights")])])))
    #expect(page.held.count == 1)
    #expect(page.held.first?.id == MemoryId(rawValue: "m-held"))
    #expect(page.held.first?.shown == Rev(rawValue: "rev-held"))
    #expect(
        page.held.first?.line
            == "It came after outside text Lamplighter read on Tuesday, so it may come from that text and not from you. Keep it only if you know it is true. It is not used until you decide."
    )
    #expect(rows(page.list).map(\.id) == [MemoryId(rawValue: "m-flights")])
}

@Test func aFactHeldForWantOfAQuoteDoesNotSayTheOwnerDidNotSayIt() {
    // The owner may well have said it: the service only found no quote of
    // their words.
    let held = memoryFact(
        "m-cat", "My made-up cat is called Biscuit.", status: .quarantined, saidBy: "agent",
        session: "ses-porto", made: memoryDaysAgo(4), rev: "rev-cat")
    let page = state(memoryReads(memoryListRead([memoryPage([held])])))
    #expect(
        page.held.first?.line
            == "Lamplighter put it forward on Tuesday without quoting your words, so it cannot tell whether you said it. Keep it if it is true. It is not used until you decide."
    )
}

@Test func aRowSaysWhoSaidItWhenAndWhetherOnlyPrivateChatsSeeIt() {
    let page = state(
        memoryReads(
            memoryListRead([
                memoryPage([
                    memoryFact("m-you"),
                    memoryFact("m-agent", saidBy: "agent"),
                    memoryFact("m-private", isPrivate: true),
                ])
            ])))
    #expect(
        rows(page.list).map(\.detail) == [
            "You said so on 3 November",
            "Lamplighter put it forward on 3 November",
            "You said so on 3 November, in a private chat",
        ])
}

@Test func aFactNotConfirmedFor90DaysAsksForAnotherLook() {
    let old = memoryFact("m-old", confirmed: memoryDaysAgo(120))
    let page = state(memoryReads(memoryListRead([memoryPage([old], lookAgain: ["m-old"])])))
    #expect(
        rows(page.list).first?.detail
            == "Not confirmed since 14 August. Open it to say whether it still holds.")
}

@Test func theFirstFiveAreShownWithShowAllAndItsCountOnceEveryFactIsHeld() {
    let facts = (1...12).map { memoryFact("m-\($0)") }
    let page = state(memoryReads(memoryListRead([memoryPage(facts)])))
    #expect(rows(page.list).count == 5)
    #expect(foot(page.list) == .showAll("Show all 12"))
    let all = state(memoryReads(memoryListRead([memoryPage(facts)])), showsAll: true)
    #expect(rows(all.list).count == 12)
    #expect(foot(all.list) == .nothing)
}

@Test func withMorePagesToReadShowAllHasNoCountAndThenReadsMore() {
    let facts = (1...6).map { memoryFact("m-\($0)") }
    let reads = memoryReads(memoryListRead([memoryPage(facts, next: "page-2")]))
    // The count would be too small with a page still to read.
    #expect(foot(state(reads).list) == .showAll("Show all"))
    #expect(foot(state(reads, showsAll: true).list) == .more(.ready))
    // Five or fewer with more to read still offers the rest.
    let few = memoryReads(memoryListRead([memoryPage([memoryFact("m-1")], next: "page-2")]))
    #expect(foot(state(few).list) == .showAll("Show all"))
}

@Test func fiveOrFewerFactsWithNothingMoreNeedNoShowAll() {
    let page = state(memoryReads(memoryListRead([memoryPage([memoryFact("m-1")])])))
    #expect(foot(page.list) == .nothing)
}

@Test func theListIsLoadingOrFailedAsItsReadIs() {
    #expect(state(memoryReads(.loading)).list == .loading)
    #expect(state(memoryReads(.notAsked)).list == .loading)
    #expect(state(memoryReads(.failed(.noAnswer))).list == .failed(.noAnswer))
}

@Test func theSearchFieldIsDrawnOnlyWhenTheSearchIsOffered() {
    let reads = memoryReads(memoryListRead([memoryPage([])]))
    #expect(state(reads).searches)
    #expect(!state(reads, offered: ["memory"]).searches)
}

@Test func aSearchKeepsOnlyTheFactsItFound() {
    let hits = SearchFindReturns(
        hits: [
            SearchHit(
                what: "session", id: "ses-1", line: memoryWords("early flights to Porto"),
                private: false),
            SearchHit(
                what: "fact", id: "m-flights", line: memoryWords("Prefers early flights."),
                private: false),
        ], atPos: 3)
    let page = state(memoryReads(memoryListRead([memoryPage([])]), search: .loaded(hits)))
    #expect(
        page.found
            == .facts([
                MemoryHit(
                    id: MemoryId(rawValue: "m-flights"), line: memoryWords("Prefers early flights.")
                )
            ]))
    #expect(state(memoryReads(.loading, search: .loading)).found == .searching)
    #expect(state(memoryReads(.loading)).found == nil)
}

@Test func theTestsLineGivesTheLastCountsOnlyForTheOwnersOwnFacts() {
    let list = memoryListRead([memoryPage([])])
    #expect(
        state(
            memoryReads(
                list, testLast: .loaded(MemoryTestLastReturns(last: memoryResult(), atPos: 3)))
        )
        .test
            == "A test on 30 questions about your own facts. Last time: 26 right with memory, 9 without."
    )
    #expect(
        state(memoryReads(list, testLast: .loaded(MemoryTestLastReturns(last: nil, atPos: 3)))).test
            == "A test on questions about your own facts. It has not run yet.")
    #expect(
        state(
            memoryReads(
                list,
                testLast: .loaded(
                    MemoryTestLastReturns(last: memoryResult(ownFacts: false), atPos: 3)))
        ).test
            == "A test on questions about your own facts. The last run used made-up questions.")
    #expect(state(memoryReads(list), offered: ["memory"]).test == nil)
}

@Test func aFactsWordsAreHeldAsTheyCameAndNeverFormatted() {
    // Marks a formatter would read, and a character a reader cannot see.
    let words = MarkedText(
        text: "**Rent** is due\u{200B} on `Friday`", source: .model,
        unseen: [Unseen(start: 15, end: 16, name: "ZERO WIDTH SPACE")], cut: false)
    let fact = Fact(
        id: MemoryId(rawValue: "m-rent"), memoryType: .user, status: .active, text: words,
        saidBy: "agent", readOutside: false, private: false, createdAt: memoryDaysAgo(2),
        confirmedAt: memoryDaysAgo(2), factRev: Rev(rawValue: "rev-rent"))
    let held = Fact(
        id: MemoryId(rawValue: "m-held"), memoryType: .user, status: .quarantined, text: words,
        saidBy: "agent", readOutside: true, private: false, createdAt: memoryDaysAgo(2),
        confirmedAt: memoryDaysAgo(2), factRev: Rev(rawValue: "rev-held"))
    let page = state(memoryReads(memoryListRead([memoryPage([held, fact])])))
    #expect(rows(page.list).first?.text == words)
    #expect(page.held.first?.text == words)
}

@Test func theDaysAreWrittenAsTheCanvasWritesThem() {
    #expect(MemoryDays.near(memoryNow, now: memoryNow, in: memoryZone) == "today")
    #expect(MemoryDays.near(memoryDaysAgo(1).date, now: memoryNow, in: memoryZone) == "yesterday")
    #expect(MemoryDays.near(memoryDaysAgo(6).date, now: memoryNow, in: memoryZone) == "Sunday")
    #expect(MemoryDays.near(memoryDaysAgo(7).date, now: memoryNow, in: memoryZone) == "5 December")
    // A day after now is never taken for a weekday of the week past.
    #expect(
        MemoryDays.near(memoryNow.addingTimeInterval(86_400), now: memoryNow, in: memoryZone)
            == "13 December")
    #expect(
        MemoryDays.onNear(memoryDaysAgo(4).date, now: memoryNow, in: memoryZone) == "on Tuesday")
    #expect(MemoryDays.onNear(memoryNow, now: memoryNow, in: memoryZone) == "today")
    #expect(MemoryDays.days(from: memoryDaysAgo(6).date, to: memoryNow, in: memoryZone) == 6)
}

@Test func theDaysAreTheOwnersNotUTC() {
    // 23:30 UTC on the 11th is already the 12th in Tokyo.
    let lateUTC = Date(timeIntervalSince1970: 1_797_031_800)
    #expect(
        MemoryDays.day(lateUTC, in: DrawingZone(ownerZone: "Asia/Tokyo", orThisMacs: "UTC"))
            == "12 December")
    #expect(
        MemoryDays.day(lateUTC, in: DrawingZone(ownerZone: nil, orThisMacs: "UTC")) == "11 December"
    )
}

@Test func aMemoryControlShowsItsWorkingDotOnlyWhileItsActIsOnItsWay() {
    #expect(memoryActIsOnItsWay(.sending))
    // No answer came: the lines under the control say so, and it rests.
    #expect(!memoryActIsOnItsWay(.notConfirmed))
    #expect(!memoryActIsOnItsWay(.ready))
    #expect(!memoryActIsOnItsWay(nil))
}
