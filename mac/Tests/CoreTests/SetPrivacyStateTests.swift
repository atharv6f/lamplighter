// The privacy page and "What left this Mac": today's sum in one sentence
// from the record's counts, the switch as the service has it, the owner's
// days as the read's period, and each row by how many and how it left.

import Foundation
import LinkRecords
import TestKit
import Testing
import Words

@testable import Core

private let zone = DrawingZone(ownerZone: "Europe/Lisbon", orThisMacs: "UTC")
private let at = Time(Date(timeIntervalSince1970: 1_796_854_504))

private func left(_ sums: [String: Int], entries: [OutwardEntry] = [])
    -> ReadState<PagedList<PrivacyLeftReturns>>
{
    .loaded(
        PagedList(
            pages: [PrivacyLeftReturns(entries: entries, sums: sums, atPos: 3)], more: .end))
}

private func page(
    _ today: ReadState<PagedList<PrivacyLeftReturns>>,
    keepHere: ReadState<PrivacyKeepHereReturns> = .loading
) -> SetPrivacyState {
    setPrivacyState(
        SetPrivacyInputs(
            today: today, keepHere: keepHere, zone: zone, leftOpens: true, secretsOpens: true,
            protectionsOpens: false))
}

@Test func todaysSumIsOneSentenceFromTheRecordsCounts() {
    let sum: AppWords =
        "41 calls to a paid model, 15 web pages, 1 message to your phone, and check-ins "
        + "to your heartbeat service."
    #expect(
        page(left(["model_call": 41, "page_read": 15, "heartbeat": 288, "phone_message": 1]))
            .today == .summed(sum))
    #expect(
        page(left(["page_read": 2, "web_search": 1])).today
            == .summed("2 web pages, and 1 web search."))
    #expect(page(left(["made_up_kind": 2, "other": 1])).today == .summed("3 sent by a tool."))
    #expect(page(left([:])).today == .summed("Nothing left this Mac today."))
    #expect(page(.failed(.noAnswer)).today == .couldNotRead)
}

@Test func theSwitchIsAsTheServiceHasIt() {
    let on = PrivacyKeepHereReturns(
        on: true, since: at,
        held: [
            HeldWork(
                wants: MarkedText(text: "a web page", source: .harness, unseen: [], cut: false),
                since: at)
        ],
        heldHash: Hash(rawValue: "made-up-held"), atPos: 3)
    #expect(
        page(left([:]), keepHere: .loaded(on)).keepHere
            == .on(since: clockTime(at.date, in: zone), held: 1))
    let off = PrivacyKeepHereReturns(
        on: false, held: [], heldHash: Hash(rawValue: "made-up-held"), atPos: 3)
    #expect(page(left([:]), keepHere: .loaded(off)).keepHere == .off)
}

@Test func thePeriodIsTheOwnersDaysToTheEndOfToday() {
    // 2026-12-09 at 11:30 PM in Lisbon, which is UTC in winter.
    let now = Date(timeIntervalSince1970: 1_796_945_400 - 86_400)
    let today = privacyLeftParams(.today, kind: nil, now: now, zone: zone)
    #expect(today.from.date == Date(timeIntervalSince1970: 1_796_947_200 - 2 * 86_400))
    #expect(today.to.date == Date(timeIntervalSince1970: 1_796_947_200 - 86_400))
    // As the service takes them: with milliseconds.
    #expect(today.from.text == "2026-12-09T00:00:00.000Z")
    #expect(today.to.text == "2026-12-10T00:00:00.000Z")
    #expect(today.kinds == nil)
    let week = privacyLeftParams(.lastSevenDays, kind: .push, now: now, zone: zone)
    #expect(week.from.date == Date(timeIntervalSince1970: 1_796_947_200 - 8 * 86_400))
    #expect(week.kinds == [.push])
}

@Test func eachRowSaysHowManyAndHowItLeft() {
    let session = SessionId(rawValue: "made-up-session")
    let entries = [
        OutwardEntry(
            at: at, outwardKind: .modelCall, to: "made-up-provider", session: session,
            rule: "made-up-rule", count: 27),
        OutwardEntry(at: at, outwardKind: .pageRead, to: "made-up.example.org", count: 1),
        OutwardEntry(at: at, outwardKind: OutwardKind(rawValue: "made_up"), to: "x", count: 2),
    ]
    let state = privacyLeftState(
        left([:], entries: entries), sessions: [:], zone: zone)
    guard case .listed(let rows, let more) = state else {
        Issue.record("not listed")
        return
    }
    #expect(more == .end)
    #expect(
        rows.map(\.what) == [
            .words("27 calls to a paid model"), .words("1 web page"),
            .notKnown(RecordText("made_up", look: .mono)),
        ])
    #expect(rows[0].to == RecordText("made-up-provider", look: .mono))
    #expect(rows[0].rule == RecordText("made-up-rule", look: .mono))
    #expect(rows[0].chat == nil)
    #expect(rows[0].time == clockTime(at.date, in: zone))
    #expect(rows[1].rule == nil)
}
