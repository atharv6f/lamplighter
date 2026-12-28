// The privacy page and "Sent from this Mac": today's rows from the record's
// sums, the two switches as the service has them, the owner's
// days as the read's period, and each row by how many and how it left.

import Foundation
import LinkRecords
import TestKit
import Testing
import Words

@testable import Core

private let zone = DrawingZone(ownerZone: "Europe/Lisbon", orThisMacs: "UTC")
private let at = Time(Date(timeIntervalSince1970: 1_796_854_504))

private func left(_ sums: [OutwardSum], entries: [OutwardEntry] = [])
    -> ReadState<PagedList<PrivacyLeftReturns>>
{
    .loaded(
        PagedList(
            pages: [PrivacyLeftReturns(entries: entries, sums: sums, atPos: 3)], more: .end))
}

private func sum(
    _ kind: OutwardKind, to place: String, changes: Bool = false, _ count: Int
) -> OutwardSum {
    OutwardSum(outwardKind: kind, to: place, changes: changes, count: count)
}

private func page(
    _ today: ReadState<PagedList<PrivacyLeftReturns>>,
    keepHere: ReadState<PrivacyKeepHereReturns> = .loading, keys: [SigningKey]? = nil
) -> SetPrivacyState {
    setPrivacyState(today: today, keepHere: keepHere, keys: keys)
}

@Test func todayHasARowForEachPlaceWithAllThatWentThere() {
    let shown = page(
        left([
            sum(.modelCall, to: "anthropic", 1_041), sum(.pageRead, to: "made-up.example", 15),
            sum(.connectorCall, to: "gmail", 4), sum(.webSearch, to: "made-up-search", 1),
            sum(.connectorCall, to: "gmail", changes: true, 1), sum(.push, to: "origin", 0),
        ]))
    #expect(
        shown.today
            == .went([
                SetPrivacyRow(place: .model("anthropic"), howMuch: "1,041 messages"),
                SetPrivacyRow(place: .websites, howMuch: "15 pages, 1 search"),
                SetPrivacyRow(place: .account("gmail"), howMuch: "4 look-ups, 1 change"),
            ]))
    #expect(page(left([])).today == .went([]))
    #expect(page(.loading).today == .loading)
    #expect(page(.failed(.noAnswer)).today == .couldNotRead)
}

@Test func aWayOutTheAppDoesNotKnowIsStillARow() {
    let shown = page(left([sum(OutwardKind(rawValue: "made_up"), to: "x", 2)]))
    #expect(shown.today == .went([SetPrivacyRow(place: .other, howMuch: "2 times")]))
}

@Test func eachPlaceHasTheNameAPersonKnows() {
    #expect(SetPrivacyWords.name(.model("anthropic")) == .words("Anthropic"))
    // A company this app has no words for is named as the record has it.
    #expect(
        SetPrivacyWords.name(.model("made-up-lab")) == .notKnown(RecordText("made-up-lab")))
    #expect(SetPrivacyWords.name(.account("gmail")) == .words("Gmail"))
    // A plan's models are the same company's.
    #expect(
        page(left([sum(.modelCall, to: "chatgpt", 2)])).today
            == .went([SetPrivacyRow(place: .model("openai"), howMuch: "2 messages")]))
}

@Test func workingOfflineIsAsTheServiceHasIt() {
    let held = HeldWork(
        wants: MarkedText(text: "a web page", source: .harness, unseen: [], cut: false),
        since: at)
    func offline(_ on: Bool, held: [HeldWork]) -> SetPrivacyOffline? {
        page(
            left([]),
            keepHere: .loaded(
                PrivacyKeepHereReturns(
                    on: on, since: on ? at : nil, held: held,
                    heldHash: Hash(rawValue: "made-up-held"), atPos: 3))
        ).offline
    }
    let does = SetPrivacyWords.offline(on: false, held: 0)
    #expect(offline(false, held: []) == SetPrivacyOffline(on: false, detail: does))
    #expect(offline(true, held: []) == SetPrivacyOffline(on: true, detail: does))
    #expect(
        offline(true, held: [held]) == SetPrivacyOffline(on: true, detail: "1 thing is waiting"))
    #expect(
        offline(true, held: [held, held])
            == SetPrivacyOffline(on: true, detail: "2 things are waiting"))
    // The switch is not drawn as off before the service said so.
    #expect(page(left([])).offline == nil)
}

@Test func touchIDIsOnOnceAKeyIsEnrolled() {
    let key = SigningKey(
        id: "made-up-key", publicKey: "bWFkZS11cA==", algorithm: "p256_sha256",
        anchor: .adminFile, enrolledAt: at, lastUsedAt: nil, uses: 0)
    #expect(page(left([]), keys: [key]).needsTouchID == true)
    #expect(page(left([]), keys: []).needsTouchID == false)
    #expect(page(left([])).needsTouchID == nil)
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
            at: at, outwardKind: .modelCall, to: "made-up-provider", changes: false,
            session: session, rule: "made-up-rule", count: 27),
        OutwardEntry(
            at: at, outwardKind: .pageRead, to: "made-up.example.org", changes: false, count: 1),
        OutwardEntry(
            at: at, outwardKind: OutwardKind(rawValue: "made_up"), to: "x", changes: false, count: 2
        ),
    ]
    let state = privacyLeftState(
        left([], entries: entries), sessions: [:], zone: zone)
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
