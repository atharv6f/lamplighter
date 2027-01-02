// What a chat shows of its links: the chip of each thing its messages link,
// the menu at its head, the lines before it is deleted or sent out, and the
// step that read another chat. A deleted one is named nowhere.

import Foundation
import LinkRecords
import TestKit
import Testing
import Words

@testable import Core

private func used(
    _ id: String, _ title: String?, kind: LinkedKind = .chat, state: LinkedState = .there,
    newer: Int = 0, isKept: Bool = false
) -> LinkInUse {
    LinkInUse(
        thingKind: kind, id: id, state: state, title: title,
        at: Time(text: "2026-12-09T09:00:00Z")!, newerTurns: newer, keptHere: isKept)
}

private func links(uses: [LinkInUse] = [], usedIn: [LinkInUse] = []) -> LinkListReturns {
    LinkListReturns(uses: uses, usedIn: usedIn, atPos: 1)
}

private func said(_ line: JobsLine?) -> String? {
    line?.pieces.map { piece in
        switch piece {
        case .words(let words): words.text
        case .record(let text):
            text.drawnPieces.map { if case .shown(let shown) = $0 { shown } else { "?" } }.joined()
        }
    }.joined()
}

@Test func aChipSaysWhatTheThingIsNowAndNeverWhatItWasCalled() {
    let link = MessageLink(thingKind: .chat, id: "trip", title: "An old name")
    #expect(linkChip(link, now: nil) == .kind(.chat))
    #expect(linkChip(link, now: links()) == .kind(.chat))
    #expect(
        linkChip(link, now: links(uses: [used("trip", "Trip to Porto", newer: 2)]))
            == .named(RecordText("Trip to Porto"), newer: 2))
    #expect(
        linkChip(link, now: links(uses: [used("trip", nil, state: .deleted)])) == .deleted(.chat))
    // A fact with the same id is another thing.
    #expect(linkChip(link, now: links(uses: [used("trip", "Tea", kind: .fact)])) == .kind(.chat))
}

private let here = SessionId(rawValue: "here")

@Test func theMenuListsOnlyWhatCanBeOpened() {
    #expect(chatLinksMenu(nil, of: here) == nil)
    #expect(chatLinksMenu(links(uses: [used("gone", nil, state: .deleted)]), of: here) == nil)
    let menu = chatLinksMenu(
        links(
            uses: [
                used("trip", "Trip to Porto"),
                used("m-0123456789ab", "Tea is green", kind: .fact),
                used("a-00000000000a", "Boat trip", kind: .artifact),
                used("prices", "Trip prices", kind: .job),
            ],
            usedIn: [used("plan", "Plan")]), of: here)
    #expect(
        menu?.uses.map(\.page) == [
            .chat(SessionId(rawValue: "trip")), .memoryFact(MemoryId(rawValue: "m-0123456789ab")),
            .artifact(here, ArtifactId(rawValue: "a-00000000000a")),
            .job(JobId(rawValue: "prices")),
        ])
    #expect(menu?.usedIn.map(\.title) == [RecordText("Plan")])
    #expect(menu?.count == 5)
    #expect(LinksWords.count(1).text == "1 link")
    #expect(LinksWords.count(3).text == "3 links")
}

@Test func deletingAChatSaysWhichChatsUsedIt() {
    #expect(usedInBeforeDeleting(nil) == nil)
    #expect(usedInBeforeDeleting(links(uses: [used("trip", "Trip")])) == nil)
    let names = ["Plan", "Pay", "House", "Tea", "Boiler"]
    #expect(
        said(usedInBeforeDeleting(links(usedIn: names.prefix(2).map { used($0, $0) })))
            == "Used in Plan and Pay. What was read there stays.")
    #expect(
        said(usedInBeforeDeleting(links(usedIn: names.map { used($0, $0) })))
            == "Used in Plan, Pay, House and 2 more. What was read there stays.")
}

@MainActor private func store(_ sessions: [Session]) -> Store {
    let store = Store()
    for session in sessions {
        store.applyRead(SessionGetReturns(session: session, atPos: 1))
    }
    return store
}

@Test func sendingTheChatOutNamesWhatItReadThatIsKeptOnThisMac() {
    let read = links(uses: [
        used("papers", "Tax papers", isKept: true), used("trip", "Trip"),
        used("m-0123456789ab", "Tea is green", kind: .fact, isKept: true),
    ])
    #expect(
        said(keptThingsRead(read)) == "That includes what it read of Tax papers and Tea is green.")
    #expect(keptThingsRead(links(uses: [used("trip", "Trip")])) == nil)
    #expect(keptThingsRead(nil) == nil)
}

@Test func theListSaysWhatEachThingIs() {
    let now = Time(text: "2026-12-09T14:00:00Z")!.date
    let zone = DrawingZone(ownerZone: "UTC", orThisMacs: "UTC")
    #expect(
        LinksWords.detail(of: madeUpChoice("trip", "Trip"), now: now, in: zone).text
            == "Chat, today")
    #expect(
        LinksWords.detail(of: madeUpChoice("tea", "Tea", kind: .fact), now: now, in: zone).text
            == "From Memory")
    let trip = madeUpChoice("trip", "Boat trip", kind: .artifact)
    #expect(LinksWords.detail(of: trip, now: now, in: zone).text == "Artifact, today")
    #expect(
        LinksWords.detail(of: madeUpChoice("prices", "Trip prices", kind: .job), now: now, in: zone)
            .text == "Job")
    #expect(LinksWords.newer(1).text == "1 newer message")
    #expect(LinksWords.newer(2).text == "2 newer messages")
}

@Test func aThingWithNoNameSaysWhatKindItIs() {
    let said: [LinkedKind: [String]] = [
        .chat: ["A chat", "A deleted chat"],
        .fact: ["A saved memory", "A deleted memory"],
        .job: ["A job", "A deleted job"],
    ]
    for (kind, words) in said {
        let lines = [LinksWords.thing(kind), LinksWords.deleted(kind)]
        #expect(lines.map(\.text) == words)
    }
}

/// The lines of the steps a chat's page shows.
@MainActor private func stepLines(in chat: Session, reading id: String, others: [Session])
    throws -> [StepLine]
{
    let store = store([chat] + others)
    _ = store.openTimeline(of: chat.id)
    let step = stepJSON("a1", step: 1, label: "read_chat", tool: "read_chat", asked: id)
    store.applyNewestPage(
        SessionTimelineReturns(
            items: [try chatRecord(messageJSON("m1", "Look")), try chatRecord(step)],
            runs: [try chatRecord(runJSON(fields: endedDone))], earlier: nil, atPos: 1),
        of: chat.id)
    let page = chatPage(
        ChatInputs(
            session: chat.id, sessionRead: .loaded(InTheStore()),
            timelineRead: .loaded(InTheStore()), sends: [], leftAlone: []),
        store: store)
    guard case .shown(let state) = page else { return [] }
    return state.rows.flatMap { row -> [StepLine] in
        guard case .work(let work) = row else { return [] }
        return work.groups.map(\.line)
    }
}

@MainActor @Test func aStepThatReadAChatNamesIt() throws {
    let trip = MadeUp.session("trip", with: ["name": .string("Trip to Porto")])
    // The owner reads this page, so one kept on this Mac is named too.
    let kept = MadeUp.session(
        "papers", with: ["name": .string("Tax papers"), "kept_here": .bool(true)])
    let open = MadeUp.session("s1")
    let named = try stepLines(in: open, reading: "trip", others: [trip, kept])
    #expect(named.map(\.target?.text) == ["Trip to Porto"])
    #expect(named.map(\.lead) == [.words("Read")])
    let keptOne = try stepLines(in: open, reading: "papers", others: [trip, kept])
    #expect(keptOne.map(\.target?.text) == ["Tax papers"])
    let gone = try stepLines(in: open, reading: "gone", others: [])
    #expect(gone.map(\.target?.text) == [nil])
    #expect(gone.map(\.lead) == [.words("Read a past chat")])
}

@MainActor @Test func aChatsLinksAreReadAgainAfterWhatCanChangeThem() throws {
    let row = try #require(readFeedRows.first { $0.read == "link.list" })
    let params: Json = .object(["session": .string("s1")])
    let store = Store()
    let item: Item = try chatRecord(messageJSON("m1", "Look"))
    #expect(row.feeds(.item(item, in: SessionId(rawValue: "s1")), params, store))
    #expect(!row.feeds(.item(item, in: SessionId(rawValue: "s2")), params, store))
    #expect(row.feeds(.marksMoved(["memory"]), params, store))
    #expect(row.feeds(.marksMoved(["sessions"]), params, store))
    #expect(!row.feeds(.marksMoved(["jobs"]), params, store))
    #expect(!row.feeds(.statusSignal, params, store))
}
