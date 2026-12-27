// The small app for Reminders, against made-up lists: what it does with a
// request, when it leaves the lists alone, and what it answers.

import Foundation
import Testing

@testable import ReminderDesk

/// Lists that hold what was added to them, and say what a test tells them to.
private final class MadeUpLists: ReminderLists {
    var access = ReminderAccess.allowed
    var refuses: (any Error)?
    /// Set to run while the lists are looked through.
    var meanwhile: () -> Void = {}
    private(set) var held: [URL: NewReminder] = [:]
    private(set) var added = 0

    func access(until: Date) async -> ReminderAccess { access }
    func hold(_ mark: URL) async -> Bool {
        meanwhile()
        return held[mark] != nil
    }
    func add(_ reminder: NewReminder, mark: URL) async throws {
        if let refuses { throw refuses }
        held[mark] = reminder
        added += 1
    }
    func remove(_ mark: URL) async throws -> Bool {
        if let refuses { throw refuses }
        return held.removeValue(forKey: mark) != nil
    }
}

private struct MadeUpFault: Error {}

private let noon = Date(timeIntervalSince1970: 1_798_372_800)

private func request(
    _ act: String, key: String = "k1", day: String = #""2026-12-28""#,
    time: String = #""12:30""#, zone: String = "America/Los_Angeles", repeats: String = "null",
    version: Int = 1
) throws -> ReminderRequest {
    let until = noon.addingTimeInterval(50).formatted(
        Date.ISO8601FormatStyle(includingFractionalSeconds: true))
    let text = #"""
        {"v": \#(version), "do": "\#(act)", "until": "\#(until)", "folder": "/made-up",
         "key": "\#(key)", "title": "Call the dentist", "day": \#(day), "time": \#(time),
         "zone": "\#(zone)", "repeats": \#(repeats), "stays_here": false}
        """#
    return try JSONDecoder().decode(ReminderRequest.self, from: Data(text.utf8))
}

private func said(
    _ request: ReminderRequest, _ lists: MadeUpLists, now: @escaping () -> Date = { noon },
    isThere: @escaping (String) -> Bool = { _ in true }
) async -> ReminderAnswer {
    await answer(request, lists: lists, now: now, isThere: isThere)
}

@Test func aReminderIsAddedFoundAndRemoved() async throws {
    let lists = MadeUpLists()
    #expect(try await said(request("find"), lists) == .notHere)
    #expect(try await said(request("add"), lists) == .added)
    #expect(try await said(request("find"), lists) == .here)
    #expect(lists.held.keys.map(\.absoluteString) == ["lamplighter://reminder/k1"])
    #expect(try await said(request("remove", key: "k2"), lists) == .notHere)
    #expect(try await said(request("remove"), lists) == .removed)
    #expect(try await said(request("find"), lists) == .notHere)
}

@Test func theSameReminderAskedForTwiceIsAddedOnce() async throws {
    let lists = MadeUpLists()
    #expect(try await said(request("add"), lists) == .added)
    #expect(try await said(request("add"), lists) == .added)
    #expect(lists.added == 1)
}

@Test(arguments: [
    (ReminderAccess.refused, ReminderAnswer.notAllowed), (.notAnswered, .notAnswered),
])
func withoutTheOwnersYesNothingIsAdded(_ access: ReminderAccess, _ says: ReminderAnswer)
    async throws
{
    let lists = MadeUpLists()
    lists.access = access
    #expect(try await said(request("add"), lists) == says)
    #expect(lists.added == 0)
}

@Test func nothingIsAddedOnceTheServiceHasGivenTheRequestUp() async throws {
    let lists = MadeUpLists()
    let late = noon.addingTimeInterval(50)
    #expect(try await said(request("add"), lists, now: { late }) == .notAnswered)
    #expect(try await said(request("add"), lists, isThere: { _ in false }) == .notAnswered)
    // It gave up while the lists were looked through.
    var isThere = true
    lists.meanwhile = { isThere = false }
    #expect(try await said(request("add"), lists, isThere: { _ in isThere }) == .notAnswered)
    #expect(lists.added == 0)
}

@Test(arguments: [
    (ReminderRefused.noList as any Error, ReminderAnswer.noList),
    (ReminderRefused.noListHere, .noListHere), (MadeUpFault(), .failed),
])
func aRefusedChangeSaysWhy(_ error: any Error, _ says: ReminderAnswer) async throws {
    let lists = MadeUpLists()
    lists.refuses = error
    #expect(try await said(request("add"), lists) == says)
}

@Test func aReminderRingsAtItsTimeWhereTheOwnerIs() throws {
    let reminder = try #require(try request("add", repeats: #""week""#).reminder)
    #expect(reminder.rings == ISO8601DateFormatter().date(from: "2026-12-28T20:30:00Z"))
    #expect(reminder.repeats == .week)
}

@Test func aWholeDayAndNoDayDoNotRing() throws {
    let whole = try #require(try request("add", time: "null").reminder)
    #expect(whole.due?.day == 28 && whole.due?.hour == nil && whole.rings == nil)
    let bare = try #require(try request("add", day: "null", time: "null").reminder)
    #expect(bare.due == nil && bare.rings == nil)
}

@Test func anythingElseIsNoRequest() {
    #expect(throws: (any Error).self) { try request("empty") }
    #expect(throws: (any Error).self) { try request("add", version: 2) }
    #expect(throws: (any Error).self) { try request("add", key: "a/b") }
    #expect(throws: (any Error).self) { try request("add", key: "") }
    #expect(throws: (any Error).self) { try request("add", day: #""2026-02-30""#) }
    #expect(throws: (any Error).self) { try request("add", day: #""soon""#) }
    #expect(throws: (any Error).self) { try request("add", time: #""24:00""#) }
    #expect(throws: (any Error).self) { try request("add", zone: "Made/Up") }
    #expect(throws: (any Error).self) { try request("add", repeats: #""hour""#) }
}

@Test func theAnswerIsOneWordInJson() {
    #expect(ReminderAnswer.notHere.text == #"{"answer": "not_here"}"#)
}
