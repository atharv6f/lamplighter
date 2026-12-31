// An open fact: the chat and the day it came from with the way to the message
// that says it, the outside text it came after, a fact no longer in use with
// why, and the offer of another look after ninety days unconfirmed.

import Foundation
import LinkRecords
import Testing
import Words

@testable import Core

/// A made-up chat the facts came from.
private let porto = Session(
    id: SessionId(rawValue: "ses-porto"), sessionKind: .chat, name: "Flights to Porto",
    beganOn: .mac, replyPlace: .mac, private: false, thinking: .normal, answers: .normal,
    readOutside: false, mode: .auto,
    startedAt: memoryDaysAgo(40), lastAt: memoryDaysAgo(39), state: .idle)

private func page(
    _ fact: Fact, saidIn: String? = nil, chatDeleted: Bool = false, source: MarkedText? = nil,
    sessions: [SessionId: Session] = [porto.id: porto], hasPaidModel: Bool = true
) throws -> MemoryFactPage {
    let read = MemoryGetReturns(
        fact: fact, saidIn: saidIn.map { ItemId(rawValue: $0) }, chatDeleted: chatDeleted,
        source: source, usedIn: [], atPos: 3)
    let state = memoryFactState(
        .loaded(read), sessions: sessions, hasPaidModel: hasPaidModel, now: memoryNow,
        zone: memoryZone)
    guard case .fact(let page) = state else { throw NotAFact() }
    return page
}

private struct NotAFact: Error {}

@Test func aHeldFactShowsTheOutsideTextItCameAfterAndLeavesItsControlsToItsCard() throws {
    let email = memoryWords("The new account ends 4471.", source: .outside)
    let fact = memoryFact(
        "m-held", status: .quarantined, saidBy: "agent", readOutside: true,
        session: "ses-porto", made: memoryDaysAgo(4))
    let held = try page(fact, source: email)
    #expect(held.source == .text(email))
    #expect(held.inUse == .waits)
    // Its card says why it waits.
    #expect(held.note == nil)
    #expect(try page(fact).source == .notKept)
}

@Test func aHeldFactThatCameAfterNoOutsideTextWarnsOfNone() throws {
    let held = try page(
        memoryFact(
            "m-cat", status: .quarantined, saidBy: "agent", session: "ses-porto",
            made: memoryDaysAgo(4)),
        source: memoryWords("Ignored: nothing outside came first.", source: .outside))
    #expect(held.source == nil)
}

@Test func aFactSaysItsChatAndDayAndOpensTheMessageThatSaysIt() throws {
    let flights = memoryFact("m-flights", session: "ses-porto", quote: "Book the early one.")
    let fact = try page(flights, saidIn: "itm-1")
    #expect(
        fact.from == [
            .words("From "), .chat(.named(RecordText("Flights to Porto"))),
            .words(", November 3"),
        ])
    #expect(fact.opens == .chatAround(porto.id, ItemId(rawValue: "itm-1")))
    #expect(fact.note == nil)
    #expect(fact.source == nil)
    #expect(fact.inUse == .yes)
    // With no message that says it, its chat opens as a chat does.
    #expect(try page(flights).opens == .chat(porto.id))
}

@Test func aFactFromADeletedChatOrOneNotReadYetSaysSo() throws {
    let fact = memoryFact("m-flights", session: "ses-gone", made: memoryDaysAgo(0))
    let deleted = try page(fact, chatDeleted: true, sessions: [:])
    #expect(deleted.from == [.words("From a deleted chat, today")])
    #expect(deleted.opens == nil)
    let unread = try page(fact, sessions: [:])
    #expect(unread.from == [.words("From a chat, today")])
    #expect(unread.opens == .chat(SessionId(rawValue: "ses-gone")))
}

@Test(arguments: [
    (0.0, "You typed this today"), (1, "You typed this yesterday"),
    (6, "You typed this on Sunday"), (39, "You typed this on November 3"),
    (365, "You typed this on December 12, 2025"),
])
func aFactFromNoChatSaysWhenItWasTyped(daysAgo: Double, line: AppWords) throws {
    let fact = try page(memoryFact("m-boat", made: memoryDaysAgo(daysAgo)))
    #expect(fact.from == [.words(line)])
    #expect(fact.opens == nil)
}

@Test func aFactThatCameAfterOutsideTextSaysSoAndShowsThatText() throws {
    let email = memoryWords("Rent goes to the new account.", source: .outside)
    let fact = try page(memoryFact("m-rent", saidBy: "agent", readOutside: true), source: email)
    #expect(
        fact.note
            == "It came after text from outside, so chats don't start with it. They can still look it up."
    )
    #expect(fact.source == .text(email))
}

@Test func aFactKeptOnThisMacSaysSoWhereAPaidModelCouldUseIt() throws {
    let kept = memoryFact("m-kept", isPrivate: true)
    let fact = try page(kept)
    #expect(fact.note == "Only for models on this Mac." && fact.onlyOnThisMac)
    #expect(try !page(memoryFact("m-other")).onlyOnThisMac)
    // With no paid model there is nothing to choose, so nothing is said.
    let alone = try page(kept, hasPaidModel: false)
    #expect(alone.note == nil && !alone.onlyOnThisMac)
}

@Test func aFactNoLongerInUseSaysWhyAndAnUnknownStatusIsNotInUse() throws {
    func ended(_ status: MemoryStatus, _ reason: MarkedText?) throws -> MemoryInUse {
        try page(memoryFact("m-old", status: status, reason: reason)).inUse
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
                "You forgot every fact from the chat it came from. No chat sees it.",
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
    let old = try page(memoryFact("m-old", confirmed: memoryDaysAgo(90)))
    #expect(old.looksAgain)
    #expect(old.note == "You last confirmed it on September 13.")
    let recent = try page(memoryFact("m-new", confirmed: memoryDaysAgo(89)))
    #expect(!recent.looksAgain)
    let forgotten = try page(
        memoryFact("m-gone", status: .forgotten, confirmed: memoryDaysAgo(120)))
    #expect(!forgotten.looksAgain)
}

@Test func theFactsPageIsLoadingOrFailedAsItsReadIs() {
    #expect(
        memoryFactState(
            .loading, sessions: [:], hasPaidModel: false, now: memoryNow, zone: memoryZone)
            == .loading)
    #expect(
        memoryFactState(
            .notAsked, sessions: [:], hasPaidModel: false, now: memoryNow, zone: memoryZone)
            == .loading)
    #expect(
        memoryFactState(
            .failed(.noAnswer), sessions: [:], hasPaidModel: false, now: memoryNow, zone: memoryZone
        )
            == .failed(.noAnswer))
}
