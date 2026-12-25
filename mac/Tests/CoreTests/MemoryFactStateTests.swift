// One fact's page: a held fact with the text it came after and the mark it
// drew, a fact in use with who said it, in which chat, whether outside text
// came first and the chat that looked it up last, a fact no longer in use with why,
// and the offer of another look after ninety days unconfirmed.

import Foundation
import LinkRecords
import Testing
import Words

@testable import Core

/// A made-up chat the facts came from.
private let porto = Session(
    id: SessionId(rawValue: "ses-porto"), sessionKind: .chat, name: "Flights to Porto",
    beganOn: .mac, replyPlace: .mac, private: false, readOutside: false, mode: .auto,
    startedAt: memoryDaysAgo(40), lastAt: memoryDaysAgo(39), state: .idle)

private func page(
    _ fact: Fact, source: MarkedText? = nil, usedIn: [FactUse] = [],
    sessions: [SessionId: Session] = [porto.id: porto]
) -> MemoryFactState {
    memoryFactState(
        .loaded(MemoryGetReturns(fact: fact, source: source, usedIn: usedIn, atPos: 3)),
        sessions: sessions, now: memoryNow, zone: memoryZone)
}

private func inUsePage(_ state: MemoryFactState) -> MemoryFactPage? {
    guard case .fact(let page) = state else { return nil }
    return page
}

@Test func aHeldFactShowsTheOutsideTextItCameAfterWithTheMarkItDrew() throws {
    let email = memoryWords("The new account ends 4471.", source: .outside)
    let state = page(
        memoryFact(
            "m-held", status: .quarantined, saidBy: "agent", readOutside: true,
            made: memoryDaysAgo(4), rev: "rev-held"),
        source: email)
    guard case .held(let held) = state else {
        Issue.record("A held fact is drawn as held")
        return
    }
    #expect(held.id == MemoryId(rawValue: "m-held"))
    #expect(held.source == email)
    #expect(held.shown == Rev(rawValue: "rev-held"))
    #expect(held.sourceLabel == "From outside: read before this fact was made, Tuesday at 2:15 PM")
    #expect(held.cameAfterOutside)
    #expect(held.lead == MemoryWords.heldLead)
    #expect(held.foot == MemoryWords.heldFoot)
    #expect(held.chat == nil)
}

@Test func aFactHeldForWantOfAQuoteNamesItsChatAndWarnsOfNoOutsideText() throws {
    let state = page(
        memoryFact(
            "m-cat", status: .quarantined, saidBy: "agent", session: "ses-porto",
            made: memoryDaysAgo(4), rev: "rev-cat"),
        source: memoryWords("Ignored: nothing outside came first.", source: .outside))
    guard case .held(let held) = state else {
        Issue.record("A held fact is drawn as held")
        return
    }
    #expect(
        held.chat
            == MemoryChat(
                session: SessionId(rawValue: "ses-porto"),
                title: [
                    .chat(.named(RecordText("Flights to Porto"))), .words(", Tuesday at 2:15 PM"),
                ]))
    #expect(!held.cameAfterOutside)
    #expect(held.source == nil)
    #expect(held.lead == MemoryWords.heldWithoutQuoteLead)
    #expect(held.foot == MemoryWords.heldWithoutQuoteFoot)
    // A chat this app has not read is named by its id, and still opens.
    let unread = page(
        memoryFact("m-cat", status: .quarantined, saidBy: "agent", session: "ses-gone"),
        sessions: [:])
    guard case .held(let unreadHeld) = unread else {
        Issue.record("A held fact is drawn as held")
        return
    }
    #expect(unreadHeld.chat?.session == SessionId(rawValue: "ses-gone"))
    #expect(unreadHeld.chat?.title.first == .record(RecordText("ses-gone", look: .mono)))
}

@Test func aFactSaysWhoSaidItInWhichChatAndWhen() throws {
    let fact = try #require(
        inUsePage(
            page(
                memoryFact("m-flights", session: "ses-porto", quote: "Book the early one."),
                source: memoryWords("Ignored: nothing outside came first.", source: .outside))))
    #expect(
        fact.from == [
            .words("You said so in the chat \""), .chat(.named(RecordText("Flights to Porto"))),
            .words("\" on November 3."),
        ])
    #expect(fact.chat == porto.id)
    #expect(fact.quote == memoryWords("Book the early one."))
    #expect(fact.note == nil)
    #expect(fact.source == nil)
    #expect(fact.inUse == .yes)
    // A chat this app has not read is not named, and nothing opens it.
    let unread = try #require(
        inUsePage(page(memoryFact("m-flights", session: "ses-gone"), sessions: [:])))
    #expect(unread.from == [.words("You said so on November 3.")])
    #expect(unread.chat == nil)
}

@Test func aFactThatCameAfterOutsideTextSaysSoAndShowsThatText() throws {
    let email = memoryWords("Rent goes to the new account.", source: .outside)
    let fact = try #require(
        inUsePage(page(memoryFact("m-rent", saidBy: "agent", readOutside: true), source: email)))
    #expect(fact.from == [.words("Lamplighter put it forward on November 3.")])
    #expect(
        fact.note
            == "It came after text from outside, so chats don't start with it. They can still look it up."
    )
    #expect(fact.source == email)
}

@Test func aPrivateFactSaysWhoSeesIt() throws {
    let fact = try #require(inUsePage(page(memoryFact("m-private", isPrivate: true))))
    #expect(fact.note == "Only private chats see it.")
}

@Test func onlyTheLastChatThatLookedItUpIsNamed() throws {
    func use(_ session: SessionId, daysAgo: Double, lookedUp: Bool = true) -> FactUse {
        FactUse(
            session: session, run: RunId(rawValue: "run"), at: memoryDaysAgo(daysAgo),
            lookedUp: lookedUp)
    }
    let gone = SessionId(rawValue: "ses-not-in-the-store")
    let used = try #require(
        inUsePage(
            page(
                memoryFact("m-flights"),
                usedIn: [
                    use(gone, daysAgo: 9), use(porto.id, daysAgo: 4),
                    use(gone, daysAgo: 1, lookedUp: false),
                ])))
    #expect(used.lastUse?.session == porto.id)
    #expect(
        used.lastUse?.line == [
            .words("Last looked up on Tuesday in the chat \""),
            .chat(.named(RecordText("Flights to Porto"))), .words("\"."),
        ])
    let given = try #require(
        inUsePage(
            page(memoryFact("m-flights"), usedIn: [use(porto.id, daysAgo: 1, lookedUp: false)])))
    #expect(given.lastUse == nil)
}

@Test func aFactNoLongerInUseSaysWhyAndAnUnknownStatusIsNotInUse() throws {
    func ended(_ status: MemoryStatus, _ reason: MarkedText?) throws -> MemoryInUse {
        try #require(inUsePage(page(memoryFact("m-old", status: status, reason: reason)))).inUse
    }
    // Lamplighter's own reasons pick the line and are never drawn.
    #expect(
        try ended(.forgotten, memoryWords("forgotten: by you, in the app", source: .harness))
            == .no("You forgot this fact. No chat sees it.", reason: nil))
    #expect(
        try ended(.forgotten, memoryWords("forgotten: upkeep", source: .harness))
            == .no("You forgot this fact. No chat sees it.", reason: nil))
    #expect(
        try ended(
            .forgotten, memoryWords("forgotten: session ses-porto forgotten", source: .harness))
            == .no(
                "You forgot the chat it came from, and this fact with it. No chat sees it.",
                reason: nil))
    #expect(
        try ended(.rejected, memoryWords("expired", source: .harness))
            == .no(
                "It waited 30 days for your OK, so it was discarded. No chat sees it.", reason: nil)
    )
    #expect(
        try ended(.rejected, memoryWords("rejected", source: .harness))
            == .no("You discarded this fact. No chat sees it.", reason: nil))
    #expect(
        try ended(.replaced, memoryWords("replaced", source: .harness))
            == .no("A newer fact replaced this one. No chat sees it.", reason: nil))
    // Words given with a forget are drawn without the service's lead.
    #expect(
        try ended(.forgotten, memoryWords("forgotten: Moved to a new flat.", source: .model))
            == .no(
                "This fact was forgotten. No chat sees it.",
                reason: memoryWords("Moved to a new flat.", source: .model)))
    #expect(
        try ended(MemoryStatus(rawValue: "archived"), nil)
            == .no("This fact is not in use.", reason: nil))
}

@Test func aFactInUseUnconfirmedForNinetyDaysIsOfferedForAnotherLook() throws {
    let old = try #require(inUsePage(page(memoryFact("m-old", confirmed: memoryDaysAgo(90)))))
    #expect(old.looksAgain)
    #expect(old.note == "You last confirmed it on September 13.")
    let recent = try #require(inUsePage(page(memoryFact("m-new", confirmed: memoryDaysAgo(89)))))
    #expect(!recent.looksAgain)
    let forgotten = try #require(
        inUsePage(page(memoryFact("m-gone", status: .forgotten, confirmed: memoryDaysAgo(120)))))
    #expect(!forgotten.looksAgain)
}

@Test func theFactsPageIsLoadingOrFailedAsItsReadIs() {
    #expect(
        memoryFactState(.loading, sessions: [:], now: memoryNow, zone: memoryZone) == .loading)
    #expect(
        memoryFactState(.notAsked, sessions: [:], now: memoryNow, zone: memoryZone) == .loading)
    #expect(
        memoryFactState(.failed(.noAnswer), sessions: [:], now: memoryNow, zone: memoryZone)
            == .failed(.noAnswer))
}
