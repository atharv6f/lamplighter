// The search: the app's own pages found by name, the service's hits in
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
    _ what: FoundKind, _ id: String, name: String? = nil, item: String? = nil,
    session: String? = nil, inItsName: Bool = false, at: String = "2026-12-09T09:00:00Z",
    replaced: Bool? = nil, type: ArtifactType? = nil
) -> SearchHit {
    SearchHit(
        what: what, id: id, name: name.map(line), line: inItsName ? nil : line("made-up words"),
        at: Time(text: at)!, keptHere: false, session: session.map(SessionId.init(rawValue:)),
        item: item.map(ItemId.init(rawValue:)), replaced: replaced, artifactType: type)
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

@Test func aLongPasteIsCutToWhatTheServiceTakes() {
    let pasted = String(repeating: "word ", count: 100)
    #expect(searchParams(pasted)?.words.unicodeScalars.count == 256)
}

@MainActor @Test func noWordsAsksNothingAndListsNoPage() {
    let state = search(" ", .notAsked)
    #expect(state == SearchState(goTo: [], found: .nothingAsked))
}

@MainActor @Test func aPageIsFoundWhenItsNameHoldsEveryWord() {
    let left = search("sent this", answer([]))
    #expect(left.goTo.map(\.name) == ["Sent from this Mac"])
    #expect(left.goTo.map(\.place) == ["Settings, Privacy"])
    #expect(search("THIS from", answer([])).goTo.map(\.name) == ["Sent from this Mac"])
    // A word in a page's line only does not find it.
    #expect(search("keychain", answer([])).goTo.isEmpty)
}

@MainActor @Test func aPageTheGateRefusesIsLeftOut() {
    let state = search("privacy", answer([])) { $0 != .settings(.privacy) }
    #expect(state.goTo.isEmpty)
    #expect(search("privacy", answer([])).goTo.map(\.name) == ["Privacy"])
}

@MainActor @Test func theHitsComeInGroupsInTheCanvasOrderKeepingTheServicesOrderInside() {
    let state = search(
        "keys",
        answer([
            hit(.skill, "release-notes"), hit(.job, "morning-notes"), hit(.chat, "ses_b"),
            hit(.artifact, "a-00000000000a", session: "ses_a"),
            hit(.fact, "mem_a"), hit(.chat, "ses_a"),
            hit(FoundKind(rawValue: "a kind not known"), "x"),
        ]))
    guard case .groups(let groups) = state.found else {
        Issue.record("no groups: \(state.found)")
        return
    }
    #expect(groups.map(\.kind) == [.chat, .artifact, .fact, .job, .skill])
    #expect(
        groups[0].hits.map(\.opens) == [
            .chat(SessionId(rawValue: "ses_b")), .chat(SessionId(rawValue: "ses_a")),
        ])
    // The rows from the top, as the arrows go along them.
    let pages: [Route] = [.settings(.secrets), .settings(.models)]
    #expect(state.openings == pages + groups.flatMap(\.hits).map(\.opens))
}

@MainActor @Test func aChatHitNamesTheStretchAroundItsItem() {
    let state = search("Made-up words", answer([hit(.chat, "ses_a", item: "itm_7")]))
    guard case .groups(let groups) = state.found else {
        Issue.record("no groups: \(state.found)")
        return
    }
    // The word is the one the service looked for in the item: the first typed.
    #expect(
        groups[0].hits[0].opens
            == .chatAround(SessionId(rawValue: "ses_a"), ItemId(rawValue: "itm_7"), word: "made-up")
    )
}

@MainActor @Test func eachOtherKindOpensItsOwnPage() {
    let state = search(
        "made-up",
        answer([hit(.job, "morning-notes"), hit(.fact, "mem_a"), hit(.skill, "release-notes")]))
    guard case .groups(let groups) = state.found else {
        Issue.record("no groups: \(state.found)")
        return
    }
    #expect(
        groups.flatMap(\.hits).map(\.opens) == [
            .memoryFact(MemoryId(rawValue: "mem_a")), .job(JobId(rawValue: "morning-notes")),
            .skill(SkillName(rawValue: "release-notes")),
        ])
    #expect(groups[0].hits[0].title == .text(line("made-up words")))
    #expect(groups[0].hits[0].line == nil)
}

/// The rows found of one kind.
@MainActor private func rows(_ hits: [SearchHit], store: Store = Store()) -> [SearchHitRow] {
    guard case .groups(let groups) = search("made-up", answer(hits), store: store).found else {
        return []
    }
    return groups.flatMap(\.hits)
}

@MainActor @Test func anArtifactOpensBesideItsChatOrAloneOnceThatIsDeleted() {
    let id = ArtifactId(rawValue: "a-00000000000a")
    let found = rows([
        hit(
            .artifact, id.rawValue, name: "Notes", session: "ses_a", inItsName: true,
            type: .document),
        hit(.artifact, id.rawValue, name: "Notes", type: .document),
    ])
    #expect(
        found.map(\.opens) == [.artifact(SessionId(rawValue: "ses_a"), id), .artifactAlone(id)])
    #expect(found.map(\.title) == [.text(line("Notes")), .text(line("Notes"))])
    // What it is, or the words found in it.
    #expect(found.map(\.about) == [.words("Document"), nil])
    #expect(found.map(\.line) == [nil, line("made-up words")])
}

@MainActor @Test func wordsInAJobsRunOpenTheRunWhereTheyAre() {
    let found = rows([hit(.job, "bins", name: "Bins", item: "itm_7", session: "ses_run")])
    #expect(
        found.map(\.opens) == [
            .chatAround(
                SessionId(rawValue: "ses_run"), ItemId(rawValue: "itm_7"), word: "made-up")
        ])
    #expect(found.map(\.title) == [.text(line("Bins"))])
}

@MainActor @Test func aFactNamesTheChatItCameFrom() {
    let store = Store()
    let lisbon = MadeUp.session("ses_a", with: ["name": .string("Lisbon trip")])
    store.sessions = [lisbon.id: lisbon]
    let found = rows([hit(.fact, "mem_a", session: "ses_a"), hit(.fact, "mem_b")], store: store)
    #expect(found.map(\.about) == [.from(.named(RecordText("Lisbon trip"))), nil])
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
            hit(.chat, "ses_a", at: "2026-12-07T09:00:00Z"),
            hit(.chat, "ses_not_held"),
        ]),
        store: store)
    guard case .groups(let groups) = state.found else {
        Issue.record("no groups: \(state.found)")
        return
    }
    let rows = groups[0].hits
    #expect(rows.map(\.title) == [.chat(.named(RecordText("Lisbon trip"))), .chat(.unnamed)])
    #expect(rows.map(\.about) == [.words("Started on your phone."), nil])
    #expect(rows.map(\.day) == ["Monday", "Today"])
}

@MainActor @Test func aHitTheGateRefusesIsLeftOutAndAnEmptyGroupWithIt() {
    let state = search("made-up", answer([hit(.job, "morning-notes"), hit(.chat, "ses_a")])) {
        $0.name != .job
    }
    guard case .groups(let groups) = state.found else {
        Issue.record("no groups: \(state.found)")
        return
    }
    #expect(groups.map(\.kind) == [.chat])
}

@MainActor @Test func theReadOnItsWayAndAFailedReadAreSaid() {
    #expect(search("privacy", .loading).found == .searching)
    #expect(search("privacy", .failed(.noAnswer)).found == .failed)
    // The pages are found while the service is still searching.
    #expect(search("privacy", .loading).goTo.count == 1)
}

@MainActor @Test func theChatsFoundThatTheStoreDoesNotHoldAreReadEachOnce() {
    let store = Store()
    let held = MadeUp.session("ses_a", with: ["name": .string("Lisbon trip")])
    store.sessions = [held.id: held]
    let found = answer([
        hit(.chat, "ses_a"),
        hit(.chat, "ses_in_a_folder", item: "m1"),
        hit(.job, "j1"),
        hit(.chat, "ses_in_a_folder", item: "m2"),
        hit(.fact, "mem_a", session: "ses_other"),
        // It is opened by its session, whose name is not shown.
        hit(.artifact, "a-00000000000a", session: "ses_not_named"),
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
        "made-up", answer([hit(.chat, "ses_a", replaced: true), hit(.chat, "ses_a")]),
        store: store)
    guard case .groups(let groups) = state.found else {
        Issue.record("no groups: \(state.found)")
        return
    }
    #expect(
        groups[0].hits.map(\.about) == [
            .words("Earlier version."), .words("Started on your phone."),
        ])
}
