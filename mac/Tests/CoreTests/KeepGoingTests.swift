// The offer to do the same again every week: its words, when its line is
// drawn, and that it goes once the owner answers.

import LinkRecords
import TestKit
import Testing

@testable import Core

private func offering(
    weekday: String = "Friday", until: String? = nil, state: String = "idle"
) -> String {
    let untilField = until.map { madeUpWords($0, source: "model") } ?? "null"
    let offer = #"""
        , "offer": {"id": "o1", "weekday": "\#(weekday)", "times": 3, "until": \#(untilField),
         "yes": \#(madeUpWords("Yes, do this every Friday from now on.")),
         "at": "2026-12-09T22:17:04Z"}}
        """#
    return sessionJSON(state: state).dropLast() + offer
}

@MainActor private func offers(_ session: String, sends: [MessageRow] = []) throws -> [KeepGoingRow]
{
    let store = try chatStore(
        session: session, items: [messageJSON("m1", "Where is it?"), replyJSON("y1")],
        runs: [runJSON(fields: endedDone)])
    return shownRows(store, sends: sends).compactMap { row in
        if case .keepGoing(let offer) = row { offer } else { nil }
    }
}

@MainActor @Test func anOfferIsTheLastLineOfItsChat() throws {
    let store = try chatStore(
        session: offering(), items: [messageJSON("m1", "Where is it?"), replyJSON("y1")],
        runs: [runJSON(fields: endedDone)])
    #expect(shownRows(store).last?.id == "offer:o1")
}

@MainActor @Test func anOfferSaysTheDayAndHowOftenYouAsked() throws {
    let offer = try #require(try offers(offering()).first)
    #expect(offer.title.text == "Keep doing this every Friday")
    #expect(offer.until == nil)
    #expect(offer.why.text == "You've asked on 3 Fridays")
    #expect(offer.yes.text == "Yes, do this every Friday from now on.")
}

@MainActor @Test func anOfferThatEndsSaysWhatEndsIt() throws {
    let offer = try #require(try offers(offering(until: "your parcel has arrived")).first)
    #expect(offer.title.text == "Keep doing this every Friday until ")
    #expect(offer.until?.text == "your parcel has arrived")
}

@MainActor @Test func aDayThisAppDoesNotKnowHasNoLine() throws {
    #expect(try offers(offering(weekday: "Someday")).isEmpty)
}

@MainActor @Test func noOfferIsDrawnWhileARunWorks() throws {
    #expect(try offers(offering(state: "working")).isEmpty)
}

@MainActor @Test func aChatWithNoOfferHasNoLine() throws {
    #expect(try offers(sessionJSON()).isEmpty)
}

@MainActor @Test func theOfferGoesOnceAMessageOfYoursIsOnItsWay() throws {
    let message: Item = try chatRecord(messageJSON("m2", "Yes, do this every Friday"))
    guard case .message(let item) = message else {
        Issue.record("The record is no message")
        return
    }
    #expect(try offers(offering(), sends: [MessageRow(saved: item, ahead: nil)]).isEmpty)
}
