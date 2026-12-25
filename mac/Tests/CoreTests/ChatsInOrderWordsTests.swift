// The day a list of chats gives each chat: from the owner's own day and
// zone, "Today", "Yesterday", the weekday within the week, then the date.

import Foundation
import LinkRecords
import Testing
import Words

@testable import Core

private let london = DrawingZone(ownerZone: "Europe/London", orThisMacs: "UTC")
/// Wednesday, December 9, 2026, 2:15 PM in London.
private let wednesday = Date(timeIntervalSince1970: 1_796_825_700)

private func at(_ text: String) -> Date {
    Time(text: text)!.date
}

@Test func theDayOfAChatIsSaidFromTheOwnersDay() {
    #expect(
        ChatsInOrderWords.day(of: at("2026-12-09T00:30:00Z"), now: wednesday, in: london) == "Today"
    )
    #expect(
        ChatsInOrderWords.day(of: at("2026-12-08T23:59:00Z"), now: wednesday, in: london)
            == "Yesterday")
    #expect(
        ChatsInOrderWords.day(of: at("2026-12-05T10:00:00Z"), now: wednesday, in: london)
            == "Saturday")
    #expect(
        ChatsInOrderWords.day(of: at("2026-12-03T10:00:00Z"), now: wednesday, in: london)
            == "Thursday")
    #expect(
        ChatsInOrderWords.day(of: at("2026-12-02T10:00:00Z"), now: wednesday, in: london) == "Dec 2"
    )
    #expect(
        ChatsInOrderWords.day(of: at("2025-12-02T10:00:00Z"), now: wednesday, in: london)
            == "Dec 2, 2025")
    // A clock a little ahead does not make a day in the future.
    #expect(
        ChatsInOrderWords.day(of: at("2026-12-10T10:00:00Z"), now: wednesday, in: london) == "Today"
    )
}

@Test func theDayFollowsTheOwnersZoneNotUTC() {
    // 11:30 PM UTC on Tuesday is already Wednesday in Tokyo.
    let tokyo = DrawingZone(ownerZone: "Asia/Tokyo", orThisMacs: "UTC")
    #expect(
        ChatsInOrderWords.day(of: at("2026-12-08T23:30:00Z"), now: wednesday, in: tokyo) == "Today")
    #expect(
        ChatsInOrderWords.day(of: at("2026-12-08T23:30:00Z"), now: wednesday, in: london)
            == "Yesterday")
}

@Test func removingAFolderSaysWhatHappensToItsChats() {
    #expect(ChatsInOrderWords.removeKeeps(chats: 0) == "It has no chats.")
    #expect(
        ChatsInOrderWords.removeKeeps(chats: 1) == "Its chat is kept. It goes back to the list.")
    #expect(
        ChatsInOrderWords.removeKeeps(chats: 2) == "Its 2 chats are kept. They go back to the list."
    )
}
