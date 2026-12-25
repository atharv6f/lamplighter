// The search page: the app's own pages found by name, the service's hits in
// groups by what they are, each hit naming where it opens, and a page or a
// hit the gate refuses left out.

import Foundation
import LinkRecords
import TestKit
import Testing
import Words

@testable import Core

private let london = DrawingZone(ownerZone: "Europe/London", orThisMacs: "UTC")
/// Wednesday, December 9, 2026, 2:15 PM in London.
private let wednesday = Date(timeIntervalSince1970: 1_796_825_700)

private func line(_ text: String) -> MarkedText {
    MarkedText(text: text, source: .harness, unseen: [], cut: false)
}

private func hit(
    _ what: String, _ id: String, item: String? = nil, at: String? = nil, isPrivate: Bool = false,
    replaced: Bool? = nil
) -> SearchHit {
    SearchHit(
        what: what, id: id, item: item.map(ItemId.init(rawValue:)), line: line("made-up words"),
        at: at.flatMap { Time(text: $0) }, private: isPrivate, replaced: replaced)
}

private func answer(_ hits: [SearchHit]) -> ReadState<SearchFindReturns> {
    .loaded(SearchFindReturns(hits: hits, atPos: 1))
}

@MainActor private func search(
    _ words: String, _ answer: ReadState<SearchFindReturns>, store: Store = Store(),
    opens: (Route) -> Bool = { _ in true }
) -> SearchState {
    searchState(
        words: words, answer: answer, store: store, now: wednesday, zone: london, opens: opens)
}

@Test func theWordsAskedForAreTheTypedWordsWithOneSpaceBetween() {
    #expect(searchParams("  Lisbon   Trip ") == SearchFindParams(words: "lisbon trip"))
    #expect(searchParams("   ") == nil)
    #expect(searchParams("") == nil)
}

@MainActor @Test func noWordsAsksNothingAndListsNoPage() {
    let state = search(" ", .notAsked)
    #expect(state == SearchState(goTo: [], found: .nothingAsked))
}

@MainActor @Test func aPageIsFoundWhenItsNameHoldsEveryWord() {
    let phone = search("phone", answer([]))
    #expect(phone.goTo.map(\.name) == ["Phone", "Token for the phone"])
    #expect(phone.goTo.map(\.place) == ["Settings", "Settings, Privacy"])
    let token = search("PHONE token", answer([]))
    #expect(token.goTo.map(\.name) == ["Token for the phone"])
    // A word in a page's line only does not find it.
    #expect(search("unpair", answer([])).goTo.isEmpty)
}

@MainActor @Test func aPageTheGateRefusesIsLeftOut() {
    let state = search("phone", answer([])) { $0 != .settings(.phone) }
    #expect(state.goTo.map(\.name) == ["Token for the phone"])
}

@MainActor @Test func theHitsComeInGroupsInTheCanvasOrderKeepingTheServicesOrderInside() {
    let state = search(
        "made-up",
        answer([
            hit("skill", "release-notes"), hit("job", "morning-notes"), hit("session", "ses_b"),
            hit("fact", "mem_a"), hit("session", "ses_a"), hit("a kind not known", "x"),
        ]))
    guard case .groups(let groups) = state.found else {
        Issue.record("no groups: \(state.found)")
        return
    }
    #expect(groups.map(\.kind) == [.chat, .job, .fact, .skill])
    #expect(
        groups[0].hits.map(\.opens) == [
            .chat(SessionId(rawValue: "ses_b"), around: nil),
            .chat(SessionId(rawValue: "ses_a"), around: nil),
        ])
}

@MainActor @Test func aChatHitNamesTheStretchAroundItsItem() {
    let state = search("Made-up words", answer([hit("session", "ses_a", item: "itm_7")]))
    guard case .groups(let groups) = state.found else {
        Issue.record("no groups: \(state.found)")
        return
    }
    let opening = groups[0].hits[0].opens
    // The word is the one the service looked for in the item: the first typed.
    #expect(
        opening
            == .chat(
                SessionId(rawValue: "ses_a"), around: ItemId(rawValue: "itm_7"), word: "made-up"))
    #expect(
        opening.route
            == .chatAround(SessionId(rawValue: "ses_a"), ItemId(rawValue: "itm_7"), word: "made-up")
    )
    #expect(
        SearchOpening.chat(SessionId(rawValue: "ses_a"), around: nil).route
            == .chat(SessionId(rawValue: "ses_a")))
}

@MainActor @Test func eachOtherKindOpensItsOwnPage() {
    let state = search(
        "made-up",
        answer([hit("job", "morning-notes"), hit("fact", "mem_a"), hit("skill", "release-notes")]))
    guard case .groups(let groups) = state.found else {
        Issue.record("no groups: \(state.found)")
        return
    }
    #expect(
        groups.flatMap(\.hits).map(\.opens.route) == [
            .job(JobId(rawValue: "morning-notes")), .memoryFact(MemoryId(rawValue: "mem_a")),
            .skill(SkillName(rawValue: "release-notes")),
        ])
    #expect(groups[1].hits[0].title == .found(line("made-up words")))
    #expect(groups[1].hits[0].line == nil)
}

@MainActor @Test func aChatHitIsNamedAsTheSideMenuNamesItAndSaysItBeganOnThePhone() {
    let store = Store()
    let lisbon = MadeUp.session(
        "ses_a",
        with: [
            "name": .string("Lisbon trip"), "began_on": .string("phone"),
            "reply_place": .string("phone"),
        ])
    store.sessions = [lisbon.id: lisbon]
    let state = search(
        "made-up",
        answer([
            hit("session", "ses_a", at: "2026-12-07T09:00:00Z"),
            hit("session", "ses_not_held", isPrivate: true),
        ]),
        store: store)
    guard case .groups(let groups) = state.found else {
        Issue.record("no groups: \(state.found)")
        return
    }
    let rows = groups[0].hits
    #expect(rows.map(\.title) == [.chat(.named(RecordText("Lisbon trip"))), .chat(.unnamed)])
    #expect(rows.map(\.before) == ["Started on your phone.", nil])
    #expect(rows.map(\.day) == ["Monday", nil])
    #expect(rows.map(\.isPrivate) == [false, true])
}

@MainActor @Test func aHitTheGateRefusesIsLeftOutAndAnEmptyGroupWithIt() {
    let state = search("made-up", answer([hit("job", "morning-notes"), hit("session", "ses_a")])) {
        $0.name != .job
    }
    guard case .groups(let groups) = state.found else {
        Issue.record("no groups: \(state.found)")
        return
    }
    #expect(groups.map(\.kind) == [.chat])
}

@MainActor @Test func theReadOnItsWayAndAFailedReadAreSaid() {
    #expect(search("phone", .loading).found == .searching)
    #expect(search("phone", .failed(.noAnswer)).found == .failed)
    // The pages are found while the service is still searching.
    #expect(search("phone", .loading).goTo.count == 2)
}

@MainActor @Test func theChatsFoundThatTheStoreDoesNotHoldAreReadEachOnce() {
    let store = Store()
    let held = MadeUp.session("ses_a", with: ["name": .string("Lisbon trip")])
    store.sessions = [held.id: held]
    let found = answer([
        hit("session", "ses_a"),
        hit("session", "ses_in_a_folder", item: "m1"),
        hit("job", "j1"),
        hit("session", "ses_in_a_folder", item: "m2"),
        hit("session", "ses_other"),
    ])
    #expect(
        searchChatsToRead(found, store: store)
            == [SessionId(rawValue: "ses_in_a_folder"), SessionId(rawValue: "ses_other")])
    #expect(searchChatsToRead(.loading, store: store).isEmpty)
}

@MainActor @Test func aHitInAnEarlierVersionOfItsChatSaysSo() {
    let store = Store()
    let lisbon = MadeUp.session(
        "ses_a", with: ["began_on": .string("phone"), "reply_place": .string("phone")])
    store.sessions = [lisbon.id: lisbon]
    let state = search(
        "made-up", answer([hit("session", "ses_a", replaced: true), hit("session", "ses_a")]),
        store: store)
    guard case .groups(let groups) = state.found else {
        Issue.record("no groups: \(state.found)")
        return
    }
    #expect(groups[0].hits.map(\.before) == ["Earlier version.", "Started on your phone."])
}
