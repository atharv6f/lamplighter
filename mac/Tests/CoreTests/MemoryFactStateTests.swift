// One fact's page: a held fact with the text it came after and the mark it
// drew, a fact in use with who said it, in which chat, whether outside text
// came first and the replies it shaped, a fact no longer in use with why,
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
    #expect(held.sourceLabel == "From outside: read before this fact was made, Tuesday 14:15")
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
                    .chat(.named(RecordText("Flights to Porto"))), .words(", Tuesday 14:15"),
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

@Test func aFactSaysWhoSaidItInWhichChatAndThatNothingOutsideCameFirst() throws {
    let fact = try #require(
        inUsePage(
            page(
                memoryFact("m-flights", session: "ses-porto", quote: "Book the early one."),
                source: memoryWords("Ignored: nothing outside came first.", source: .outside))))
    #expect(
        fact.quote?.label == [
            .words("You, 3 November, in the chat "), .chat(.named(RecordText("Flights to Porto"))),
        ])
    #expect(fact.quote?.words == memoryWords("Book the early one."))
    #expect(
        fact.note == "Nothing from outside had been read before it. Last confirmed on 3 November.")
    #expect(fact.source == nil)
    #expect(fact.inUse == .yes)
}

@Test func aFactThatCameAfterOutsideTextSaysSoAndShowsThatText() throws {
    let email = memoryWords("Rent goes to the new account.", source: .outside)
    let fact = try #require(
        inUsePage(page(memoryFact("m-rent", saidBy: "agent", readOutside: true), source: email)))
    #expect(fact.quote == nil)
    #expect(
        fact.note
            == "Outside text had been read before it, so no chat is given it at its start. Last confirmed on 3 November."
    )
    #expect(fact.source == email)
}

@Test func eachReplyItShapedNamesItsChatItsDayAndHowTheRunHadIt() throws {
    let unknown = SessionId(rawValue: "ses-not-in-the-store")
    let fact = try #require(
        inUsePage(
            page(
                memoryFact("m-flights"),
                usedIn: [
                    FactUse(
                        session: porto.id, run: RunId(rawValue: "run-1"), at: memoryDaysAgo(5),
                        lookedUp: false),
                    FactUse(
                        session: unknown, run: RunId(rawValue: "run-2"), at: memoryDaysAgo(2),
                        lookedUp: true),
                ])))
    #expect(fact.usedIn.map(\.session) == [porto.id, unknown])
    #expect(
        fact.usedIn.map(\.title) == [
            [.chat(.named(RecordText("Flights to Porto"))), .words(", 7 December")],
            [.record(RecordText("ses-not-in-the-store", look: .mono)), .words(", 10 December")],
        ])
    #expect(
        fact.usedIn.map(\.detail) == [
            "The run was given it at its start.", "The run looked it up.",
        ])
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
