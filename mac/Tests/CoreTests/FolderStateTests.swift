// A folder's page: what its chats wait for, its chats newest first, each with
// its day and what else the canvas says of it, the facts that came from them,
// and nothing for a folder the store does not hold.

import Foundation
import LinkRecords
import TestKit
import Testing
import Words

@testable import Core

private let london = DrawingZone(ownerZone: "Europe/London", orThisMacs: "UTC")
/// Wednesday, December 9, 2026, 2:15 PM in London.
private let wednesday = Date(timeIntervalSince1970: 1_796_825_700)

private func at(_ text: String) -> Date {
    Time(text: text)!.date
}

@MainActor private func store(_ sessions: [Session], folders: [Folder]) -> Store {
    let store = Store()
    store.sessions = Dictionary(uniqueKeysWithValues: sessions.map { ($0.id, $0) })
    store.folders = Dictionary(uniqueKeysWithValues: folders.map { ($0.id, $0) })
    return store
}

private func filed(
    _ id: String, in folder: String, last: String, fields: [String: Json] = [:]
) -> Session {
    MadeUp.session(
        id,
        with: fields.merging([
            "folder": .string(folder), "last_at": .string(last), "name": .string(id),
        ]) { given, _ in given })
}

@MainActor @Test func aFolderListsOnlyItsOwnChatsNewestFirst() throws {
    let held = store(
        [
            filed("Older", in: "fld_a", last: "2026-12-07T09:00:00Z"),
            filed("Newer", in: "fld_a", last: "2026-12-09T09:00:00Z"),
            filed("Elsewhere", in: "fld_b", last: "2026-12-09T10:00:00Z"),
            MadeUp.session("Loose"),
            filed(
                "A job's", in: "fld_a", last: "2026-12-09T11:00:00Z",
                fields: ["session_kind": .string("job")]),
        ],
        folders: [MadeUp.folder("fld_a", name: "Larkspur"), MadeUp.folder("fld_b", name: "Home")])
    let page = try #require(
        folderState(FolderId(rawValue: "fld_a"), store: held, now: wednesday, zone: london))
    #expect(page.name == RecordText("Larkspur"))
    #expect(page.savedName == "Larkspur")
    #expect(page.chats.map(\.id.rawValue) == ["Newer", "Older"])
    #expect(page.chats.map(\.line) == ["Today", "Monday"])
}

@MainActor @Test func aChatSaysItIsPrivateAndThatItBeganOnThePhone() throws {
    let held = store(
        [
            filed(
                "Tax papers", in: "fld_a", last: "2026-12-05T09:00:00Z",
                fields: ["private": .bool(true)]),
            filed(
                "Lisbon trip", in: "fld_a", last: "2026-12-07T09:00:00Z",
                fields: ["began_on": .string("phone"), "reply_place": .string("phone")]),
            filed("Larkspur release", in: "fld_a", last: "2026-12-09T09:00:00Z"),
        ],
        folders: [MadeUp.folder("fld_a", name: "Home")])
    let page = try #require(
        folderState(FolderId(rawValue: "fld_a"), store: held, now: wednesday, zone: london))
    #expect(
        page.chats.map(\.line) == ["Today", "Monday. Began on your phone", "Saturday. Private"])
}

@MainActor @Test func aFolderTheStoreDoesNotHoldHasNoPage() {
    let held = store([], folders: [MadeUp.folder("fld_a", name: "Garden")])
    #expect(
        folderState(FolderId(rawValue: "fld_gone"), store: held, now: wednesday, zone: london)
            == nil)
}

@MainActor @Test func anEmptyFolderHasAPageWithNoChats() throws {
    let held = store([MadeUp.session("Loose")], folders: [MadeUp.folder("fld_a", name: "Garden")])
    let page = try #require(
        folderState(FolderId(rawValue: "fld_a"), store: held, now: wednesday, zone: london))
    #expect(page.chats.isEmpty)
}

private func waits(
    _ id: String, in session: String, since: String, putOffUntil: String? = nil
) -> AttentionEntry {
    AttentionEntry(
        id: id, kind: .question, since: Time(text: since)!, line: modelText("asks"),
        putOffUntil: putOffUntil.flatMap { Time(text: $0) },
        session: SessionId(rawValue: session))
}

@MainActor @Test func whatTheFoldersChatsWaitForIsOpenNowTheLongestFirst() throws {
    let held = store(
        [
            filed("Survey", in: "fld_a", last: "2026-12-09T09:00:00Z"),
            filed("Paint", in: "fld_a", last: "2026-12-08T09:00:00Z"),
            filed("Elsewhere", in: "fld_b", last: "2026-12-09T10:00:00Z"),
        ],
        folders: [MadeUp.folder("fld_a", name: "The boat"), MadeUp.folder("fld_b", name: "Home")])
    held.attention = [
        waits("new", in: "Survey", since: "2026-12-09T09:00:00Z"),
        waits("old", in: "Paint", since: "2026-12-08T09:00:00Z"),
        waits("other", in: "Elsewhere", since: "2026-12-07T09:00:00Z"),
        waits(
            "later", in: "Paint", since: "2026-12-07T09:00:00Z",
            putOffUntil: "2026-12-10T09:00:00Z"),
        waits(
            "back", in: "Paint", since: "2026-12-07T09:00:00Z",
            putOffUntil: "2026-12-09T09:00:00Z"),
    ]
    let page = try #require(
        folderState(FolderId(rawValue: "fld_a"), store: held, now: wednesday, zone: london))
    #expect(page.openNow.map(\.id) == ["back", "old", "new"])
}

@MainActor @Test func aFolderShowsTheFactsThatCameFromItsChats() {
    let held = store(
        [
            filed("Survey", in: "fld_a", last: "2026-12-09T09:00:00Z"),
            filed("Elsewhere", in: "fld_b", last: "2026-12-09T10:00:00Z"),
        ],
        folders: [MadeUp.folder("fld_a", name: "The boat"), MadeUp.folder("fld_b", name: "Home")])
    let read = memoryListRead([
        memoryPage([memoryFact("mooring", session: "Survey", about: .project)], next: "c"),
        memoryPage([
            memoryFact("early-flights", session: "Survey", about: .user),
            memoryFact("rent", session: "Elsewhere", about: .project),
            memoryFact("loose", about: .project),
        ]),
    ])
    func facts(_ folder: String, _ read: ReadState<PagedList<MemoryListReturns>>) -> [String]? {
        let state = folderFacts(
            read, in: FolderId(rawValue: folder), store: held, now: wednesday, zone: london)
        guard case .shown(let rows) = state else { return nil }
        return rows.map(\.id.rawValue)
    }
    // What is about the owner was said in this folder's chat too.
    #expect(facts("fld_a", read).map(Set.init) == ["mooring", "early-flights"])
    #expect(facts("fld_empty", read) == [])
    #expect(facts("fld_a", .loading) == nil)
}
