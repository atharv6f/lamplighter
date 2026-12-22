// A folder's page: its chats newest first, each with its day and what else
// the canvas says of it, only the chats filed in it, and nothing for a
// folder the store does not hold.

import Foundation
import LinkRecords
import TestKit
import Testing
import Words

@testable import Core

private let london = DrawingZone(ownerZone: "Europe/London", orThisMacs: "UTC")
/// Wednesday 9 December 2026, 14:15 in London.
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

@MainActor @Test func aChatSaysItIsPrivateItBeganOnThePhoneAndItNeedsTheOwner() throws {
    let held = store(
        [
            filed(
                "Tax papers", in: "fld_a", last: "2026-12-05T09:00:00Z",
                fields: ["private": .bool(true)]),
            filed(
                "Lisbon trip", in: "fld_a", last: "2026-12-07T09:00:00Z",
                fields: ["began_on": .string("phone"), "reply_place": .string("phone")]),
            filed(
                "Larkspur release", in: "fld_a", last: "2026-12-09T09:00:00Z",
                fields: ["question": .string("qst_a"), "state": .string("asking")]),
        ],
        folders: [MadeUp.folder("fld_a", name: "Home")])
    let page = try #require(
        folderState(FolderId(rawValue: "fld_a"), store: held, now: wednesday, zone: london))
    #expect(
        page.chats.map(\.line) == ["Today", "Monday. Began on your phone", "Saturday. Private"])
    #expect(page.chats.map(\.asking) == [true, false, false])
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
