// The tests of which rows a chat's page makes at once: the newest hundred,
// and in a stretch everything from the found row on.

import Core
import Foundation
import LinkRecords
import Testing

/// Made-up messages `m0` to `m<count - 1>`, each one row, oldest first.
private func messages(_ count: Int) -> [String] {
    (0..<count).map { messageJSON("m\($0)", "made-up ask \($0)", run: nil) }
}

@MainActor @Test func aLongChatMakesItsNewestHundredRowsAtOnce() throws {
    let store = try chatStore(session: sessionJSON(run: nil), items: messages(250), runs: [])
    let state = try #require(shownChat(store))
    #expect(state.rows.count == 250)
    #expect(state.firstRowMadeAtOnce(word: nil) == "message:m210")
}

@MainActor @Test func aShortChatMakesEveryRowAtOnce() throws {
    let store = try chatStore(session: sessionJSON(run: nil), items: messages(40), runs: [])
    let state = try #require(shownChat(store))
    #expect(state.firstRowMadeAtOnce(word: nil) == "message:m0")
}

@MainActor @Test func aChatWithNoRowsMakesNone() throws {
    let store = try chatStore(session: sessionJSON(run: nil), items: [], runs: [])
    let state = try #require(shownChat(store))
    #expect(state.firstRowMadeAtOnce(word: nil) == nil)
}

@MainActor @Test func aStretchMakesItsFoundRowAtOnceThoughItIsOlder() throws {
    let store = try chatStore(session: sessionJSON(run: nil), items: [], runs: [])
    let read = ReadState<SessionTimelineReturns>.loaded(
        SessionTimelineReturns(
            items: try messages(250).map { try chatRecord($0) }, runs: [], earlier: nil,
            atPos: 90))
    let page = chatStretchPage(
        ChatInputs(
            session: SessionId(rawValue: "s1"), sessionRead: .loaded(InTheStore()),
            timelineRead: .loaded(InTheStore()), sends: [], leftAlone: []),
        around: ItemId(rawValue: "m20"), read: read, store: store)
    guard case .shown(let state) = page else {
        Issue.record("The stretch is not shown")
        return
    }
    #expect(state.firstRowMadeAtOnce(word: "ask") == "message:m20")
}
