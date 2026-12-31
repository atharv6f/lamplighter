// The memory page's state: a card for each held fact with the mark it drew, the
// facts in use under what they are about or under when they were made, newest
// first, and a fact's words kept exactly as they came.

import Foundation
import LinkRecords
import Testing
import Words

@testable import Core

@MainActor private func state(_ facts: [Fact], by order: MemoryOrder = .subject) -> MemoryState {
    memoryState(
        memoryListRead([memoryPage(facts)]), MemoryShown(by: order), store: Store(), now: memoryNow,
        zone: memoryZone)
}

private func groups(_ list: MemoryList) -> [MemoryGroup] {
    guard case .groups(let groups, _) = list else { return [] }
    return groups
}

private func heading(_ group: MemoryGroup) -> String {
    switch group.heading {
    case .words(let words): words.text
    case .folder(let folder, _): "folder " + folder.rawValue
    }
}

/// Each heading with the ids under it.
private func outline(_ list: MemoryList) -> [String] {
    groups(list).map { group in
        heading(group) + ": " + group.rows.map(\.id.rawValue).joined(separator: " ")
    }
}

@MainActor @Test func aHeldFactIsACardWithItsMarkAndNotARow() {
    let held = memoryFact(
        "m-held", "The landlord's new account ends 4471.", status: .quarantined,
        saidBy: "agent", readOutside: true, made: memoryDaysAgo(4), rev: "rev-held")
    let page = state([held, memoryFact("m-flights")])
    #expect(page.held.map(\.id) == [MemoryId(rawValue: "m-held")])
    #expect(page.held.first?.shown == Rev(rawValue: "rev-held"))
    #expect(page.held.first?.line == MemoryWords.heldAfterOutside)
    #expect(page.held.first?.cameAfterOutside == true)
    #expect(outline(page.list) == ["You: m-flights"])
}

@MainActor @Test func aFactHeldForWantOfAQuoteDoesNotSayTheOwnerDidNotSayIt() {
    // The owner may well have said it: the service only found no quote of
    // their words.
    let held = memoryFact(
        "m-cat", "My made-up cat is called Biscuit.", status: .quarantined, saidBy: "agent",
        session: "ses-porto", made: memoryDaysAgo(4), rev: "rev-cat")
    let card = state([held]).held.first
    #expect(card?.line == "No message of yours says this word for word")
    #expect(card?.cameAfterOutside == false)
}

@MainActor @Test func bySubjectTheHeadingsKeepTheirOrderAndTheNewestFactIsFirst() {
    let page = state([
        memoryFact("where", made: memoryDaysAgo(1), about: .reference),
        memoryFact("new-kind", made: memoryDaysAgo(2), about: MemoryType(rawValue: "made_up")),
        memoryFact("older", made: memoryDaysAgo(30)),
        memoryFact("newer", made: memoryDaysAgo(3)),
        memoryFact("how", made: memoryDaysAgo(50), about: .feedback),
        memoryFact("work", made: memoryDaysAgo(60), about: .project),
    ])
    #expect(
        outline(page.list) == [
            "You: newer older", "How you like things: how", "Your work: work",
            "Where things are: where", "Other: new-kind",
        ])
}

@MainActor @Test func whatIsAboutTheOwnersWorkGoesUnderItsChatsFolder() {
    let store = Store()
    let folder = FolderId(rawValue: "boat")
    store.folders[folder] = Folder(id: folder, name: "The boat", sessions: 1)
    let chat = SessionId(rawValue: "ses-mooring")
    store.sessions[chat] = Session(
        id: chat, sessionKind: .chat, name: "Mooring form", beganOn: .mac, replyPlace: .mac,
        private: false, thinking: .normal, answers: .normal, readOutside: false, mode: .auto,
        folder: folder,
        startedAt: memoryDaysAgo(40), lastAt: memoryDaysAgo(39), state: .idle)
    let page = memoryState(
        memoryListRead([
            memoryPage([
                memoryFact("mooring", session: chat.rawValue, about: .reference),
                memoryFact("survey", session: chat.rawValue, about: .project),
                memoryFact("no-shellfish", session: chat.rawValue),
                memoryFact("site", about: .project),
            ])
        ]), MemoryShown(by: .subject), store: store, now: memoryNow, zone: memoryZone)
    #expect(
        outline(page.list) == [
            "You: no-shellfish", "folder boat: mooring survey", "Your work: site",
        ])
}

@MainActor @Test func byDateEachFactIsUnderTheDayItWasMade() {
    // Now is Saturday, December 12, 2026.
    let page = state(
        [
            memoryFact("nov", made: memoryDaysAgo(39)),
            memoryFact("today", made: memoryDaysAgo(0)),
            memoryFact("ahead", made: memoryDaysAgo(-1)),
            memoryFact("sunday", made: memoryDaysAgo(6)),
            memoryFact("fifth", made: memoryDaysAgo(7)),
            memoryFact("last-december", made: memoryDaysAgo(365)),
        ], by: .date)
    #expect(
        outline(page.list) == [
            "Today: ahead today", "Sunday: sunday", "December 5: fifth", "November 3: nov",
            "December 12, 2025: last-december",
        ])
}

@MainActor @Test func aRowGivesItsDayAndWhatIsWorthKnowingOfIt() {
    let old = memoryFact("old", made: memoryDaysAgo(365), confirmed: memoryDaysAgo(120))
    let page = memoryState(
        memoryListRead([
            memoryPage(
                [
                    memoryFact("today", made: memoryDaysAgo(0)),
                    memoryFact("kept", isPrivate: true), old,
                ], lookAgain: ["old"])
        ]), MemoryShown(by: .subject), store: Store(), now: memoryNow, zone: memoryZone)
    let rows = groups(page.list).flatMap(\.rows)
    #expect(rows.map(\.day) == ["Today", "Nov 3", "Dec 12, 2025"])
    #expect(rows.map(\.note) == [nil, nil, "Still true?"])
}

/// The page in this state, over facts of which one is held.
@MainActor private func state(_ shown: MemoryShown, more: String? = nil) -> MemoryState {
    memoryState(
        memoryListRead([
            memoryPage(
                [
                    memoryFact("jose", "José keeps the boat in Porto."),
                    memoryFact("rent", "Rent is due on Friday.", made: memoryDaysAgo(50)),
                    memoryFact("bank", "The rent account ends 4471.", status: .quarantined),
                ], next: more)
        ]), shown, store: Store(), now: memoryNow, zone: memoryZone)
}

@MainActor @Test func theSearchFindsEveryWordInAnyOrderAndCaseWithOrWithoutItsAccents() {
    func found(_ typed: String) -> [String] {
        let page = state(MemoryShown(by: .subject, search: typed))
        return outline(page.list) + page.held.map(\.id.rawValue)
    }
    #expect(found("porto jose") == ["You: jose"])
    #expect(found("RENT") == ["You: rent", "bank"])
    #expect(found("rent porto").isEmpty)
    #expect(found("  ") == ["You: jose rent", "bank"])
}

@MainActor @Test func aForgottenFactKeepsItsPlaceWhetherTheListStillHoldsItOrNot() {
    let rent = memoryFact("rent", "Rent is due on Friday.", made: memoryDaysAgo(50))
    let gone = memoryFact("boat", "The boat is blue.", made: memoryDaysAgo(45))
    let page = state(MemoryShown(by: .subject, forgotten: [rent, gone]))
    #expect(outline(page.list) == ["You: jose boat rent"])
    #expect(groups(page.list).flatMap(\.rows).map(\.isForgotten) == [false, true, true])
    // One whose "Forget" has no answer yet is drawn as it was.
    let lost = state(MemoryShown(by: .subject, leaving: [gone]))
    let leaving = groups(lost.list).flatMap(\.rows)
    #expect(leaving.map(\.id.rawValue) == ["jose", "boat", "rent"])
    #expect(leaving.allSatisfy { !$0.isForgotten })
}

@MainActor @Test func aFactThePageWasOpenedAtIsOutOfUseOnlyOnceTheWholeListIsRead() {
    let old = MemoryId(rawValue: "old")
    #expect(state(MemoryShown(by: .subject, openedAt: old)).outOfUse == old)
    #expect(state(MemoryShown(by: .subject, openedAt: old), more: "page-2").outOfUse == nil)
    let held = MemoryShown(by: .subject, openedAt: MemoryId(rawValue: "bank"))
    #expect(state(held).outOfUse == nil)
    // Hidden by the search, a fact is still in use.
    let hidden = MemoryShown(
        by: .subject, search: "rent", openedAt: MemoryId(rawValue: "jose"))
    #expect(state(hidden).outOfUse == nil)
}

@MainActor @Test func theFactsOfEveryPageReadAreListedAndTheListSaysThereIsMore() {
    let read = memoryListRead([
        memoryPage([memoryFact("a")], next: "page-2"),
        memoryPage([memoryFact("b", made: memoryDaysAgo(50))], next: "page-3"),
    ])
    let page = memoryState(
        read, MemoryShown(by: .subject), store: Store(), now: memoryNow, zone: memoryZone)
    #expect(outline(page.list) == ["You: a b"])
    guard case .groups(_, more: .ready) = page.list else {
        Issue.record("The list has more to read")
        return
    }
}

@MainActor @Test func aFileThatCannotBeReadIsNamedOnceHoweverManyPagesAreRead() {
    let pages = [
        memoryPage([memoryFact("a", "A made-up fact")], next: "2", unreadable: ["old.md"]),
        memoryPage([memoryFact("b", "Another made-up fact")], unreadable: ["old.md"]),
    ]

    let built = memoryState(
        memoryListRead(pages), MemoryShown(by: .subject), store: Store(), now: memoryNow,
        zone: memoryZone)

    #expect(built.unreadable == [RecordText("old.md")])
}

@MainActor @Test func theListIsLoadingOrFailedAsItsReadIs() {
    func list(_ read: ReadState<PagedList<MemoryListReturns>>) -> MemoryList {
        memoryState(
            read, MemoryShown(by: .subject), store: Store(), now: memoryNow, zone: memoryZone
        ).list
    }
    #expect(list(.loading) == .loading)
    #expect(list(.notAsked) == .loading)
    #expect(list(.failed(.noAnswer)) == .failed(.noAnswer))
}

@MainActor @Test func aFactsWordsAreHeldAsTheyCameAndNeverFormatted() {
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
    let page = state([held, fact])
    #expect(groups(page.list).first?.rows.first?.text == words)
    #expect(page.held.first?.text == words)
}

@MainActor @Test func theDaysAreWrittenAsTheCanvasWritesThem() {
    #expect(MemoryDays.near(memoryNow, now: memoryNow, in: memoryZone) == "today")
    #expect(MemoryDays.near(memoryDaysAgo(1).date, now: memoryNow, in: memoryZone) == "yesterday")
    #expect(MemoryDays.near(memoryDaysAgo(6).date, now: memoryNow, in: memoryZone) == "Sunday")
    #expect(MemoryDays.near(memoryDaysAgo(7).date, now: memoryNow, in: memoryZone) == "December 5")
    // A day after now is never taken for a weekday of the week past.
    #expect(
        MemoryDays.near(memoryNow.addingTimeInterval(86_400), now: memoryNow, in: memoryZone)
            == "December 13")
    #expect(
        MemoryDays.onNear(memoryDaysAgo(4).date, now: memoryNow, in: memoryZone) == "on Tuesday")
    #expect(MemoryDays.onNear(memoryNow, now: memoryNow, in: memoryZone) == "today")
    #expect(MemoryDays.days(from: memoryDaysAgo(6).date, to: memoryNow, in: memoryZone) == 6)
}

@MainActor @Test func theDaysAreTheOwnersNotUTC() {
    // 11:30 PM UTC on the 11th is already the 12th in Tokyo.
    let lateUTC = Date(timeIntervalSince1970: 1_797_031_800)
    #expect(
        dayAndWholeMonth(lateUTC, in: DrawingZone(ownerZone: "Asia/Tokyo", orThisMacs: "UTC"))
            == "December 12")
    #expect(
        dayAndWholeMonth(lateUTC, in: DrawingZone(ownerZone: nil, orThisMacs: "UTC"))
            == "December 11"
    )
}

@MainActor @Test func aMemoryControlShowsItsWorkingDotOnlyWhileItsActIsOnItsWay() {
    #expect(memoryActIsOnItsWay(.sending))
    // No answer came: the lines under the control say so, and it rests.
    #expect(!memoryActIsOnItsWay(.notConfirmed))
    #expect(!memoryActIsOnItsWay(.ready))
    #expect(!memoryActIsOnItsWay(nil))
}
