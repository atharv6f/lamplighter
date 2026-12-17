// The timelines of the chats the owner opened: which are held, items that
// arrive between a read and its answer, and where an item goes.

import Core
import Foundation
import LinkRecords
import TestKit
import Testing

private let chat = SessionId(rawValue: "s1")

private func itemEvent(_ pos: Pos, _ item: Item, in session: SessionId = chat) -> WatchChangesParams
{
    WatchChangesParams(
        pos: pos, at: Time(Date(timeIntervalSince1970: 1_796_854_504)),
        changes: [.item(ItemChange(session: session, item: item))])
}

@MainActor private func ids(_ store: Store, _ session: SessionId = chat) -> [String] {
    (store.timelines[session]?.items ?? []).map {
        switch $0 {
        case .message(let item): item.id.rawValue
        case .reply(let item): item.id.rawValue
        default: "other"
        }
    }
}

/// A store holding the chat's timeline with messages at seconds 10, 20 and 30.
@MainActor private func storeWithTimeline(earlier: String? = "older") -> Store {
    let store = Store()
    store.applySnapshot(MadeUp.snapshot(head: 100))
    _ = store.openTimeline(of: chat)
    store.applyNewestPage(
        MadeUp.timelinePage(
            [
                MadeUp.messageItem("i10", second: 10), MadeUp.messageItem("i20", second: 20),
                MadeUp.messageItem("i30", second: 30),
            ], earlier: earlier, at: 100), of: chat)
    return store
}

@MainActor @Test func theOpenChatAndTheFourBeforeItAreHeld() {
    let store = Store()
    let sessions = (1...6).map { SessionId(rawValue: "s\($0)") }
    for session in sessions.prefix(5) {
        #expect(store.openTimeline(of: session))
    }
    // Opening a held one again needs no read, and makes it the newest.
    #expect(store.openTimeline(of: sessions[0]) == false)
    #expect(store.openTimeline(of: sessions[5]))
    #expect(Set(store.timelines.keys) == Set(sessions).subtracting([sessions[1]]))
}

@MainActor @Test func anItemForATimelineNotHeldIsDropped() {
    let store = Store()
    store.applySnapshot(MadeUp.snapshot(head: 1))
    store.applyChanges(itemEvent(2, MadeUp.messageItem("i1", second: 1)))
    #expect(store.timelines.isEmpty)
}

@MainActor @Test func anItemBetweenTheReadAndItsAnswerIsLaidOverThePage() {
    let store = Store()
    store.applySnapshot(MadeUp.snapshot(head: 100))
    _ = store.openTimeline(of: chat)
    store.applyChanges(itemEvent(101, MadeUp.messageItem("i40", second: 40)))
    store.applyChanges(itemEvent(102, MadeUp.messageItem("i25", second: 25)))
    #expect(ids(store) == [])
    // The page was read at 101: it already holds i40, and not i25.
    store.applyNewestPage(
        MadeUp.timelinePage(
            [MadeUp.messageItem("i20", second: 20), MadeUp.messageItem("i40", second: 40)],
            at: 101), of: chat)
    #expect(ids(store) == ["i20", "i25", "i40"])
}

@MainActor @Test func anItemGoesInByItsTime() {
    let store = storeWithTimeline()
    store.applyChanges(itemEvent(101, MadeUp.messageItem("i40", second: 40)))
    store.applyChanges(itemEvent(102, MadeUp.messageItem("i25", second: 25)))
    // Older than everything held, while older pages are not loaded.
    store.applyChanges(itemEvent(103, MadeUp.messageItem("i5", second: 5)))
    #expect(ids(store) == ["i10", "i20", "i25", "i30", "i40"])
}

@MainActor @Test func anItemOlderThanAllGoesFirstWhenTheSessionsStartIsHeld() {
    let store = storeWithTimeline(earlier: nil)
    store.applyChanges(itemEvent(101, MadeUp.messageItem("i5", second: 5)))
    #expect(ids(store) == ["i5", "i10", "i20", "i30"])
}

@MainActor @Test func anItemAlreadyHeldReplacesItsRowUnlessOlder() {
    let store = storeWithTimeline()
    store.applyChanges(itemEvent(101, MadeUp.replyItem("i20", second: 20)))
    store.applyChanges(itemEvent(99, MadeUp.messageItem("i20", second: 20)))
    #expect(store.timelines[chat]?.items[1] == MadeUp.replyItem("i20", second: 20))
    #expect(ids(store) == ["i10", "i20", "i30"])
}

@MainActor @Test func aReplyWhoseOutIdIsDrawnReplacesThatRow() {
    let store = storeWithTimeline()
    store.applyChanges(itemEvent(101, MadeUp.replyItem("r1", second: 35, outId: "out-1")))
    store.applyChanges(itemEvent(102, MadeUp.replyItem("r2", second: 36, outId: "out-1")))
    #expect(ids(store) == ["i10", "i20", "i30", "r2"])
}

@MainActor @Test func anOlderPageGoesBeforeWhatIsHeld() {
    let store = storeWithTimeline()
    let run = MadeUp.run("r9", session: "s1")
    store.applyOlderPage(
        MadeUp.timelinePage(
            [MadeUp.messageItem("i1", second: 1), MadeUp.messageItem("i10", second: 10)],
            runs: [run], earlier: nil, at: 104), of: chat)
    #expect(ids(store) == ["i1", "i10", "i20", "i30"])
    #expect(store.timelines[chat]?.earlier == nil)
    #expect(store.runs[run.id] == run)
}

@MainActor @Test func aDeletedSessionsTimelineIsDropped() {
    let store = storeWithTimeline()
    store.applyChanges(
        WatchChangesParams(
            pos: 101, at: Time(Date(timeIntervalSince1970: 1_796_854_504)),
            changes: [.sessionDeleted(SessionDeleted(session: chat))]))
    #expect(store.timelines.isEmpty)
    #expect(store.openTimeline(of: chat))
}

@MainActor @Test func aNewestPageReadAgainKeepsWhatTheStreamBroughtAfterIt() {
    let store = storeWithTimeline()
    // The page is read again at 101; the stream brings i40 at 102 before
    // its answer, and a new i30 at 103 after the page's own.
    store.applyChanges(itemEvent(102, MadeUp.messageItem("i40", second: 40)))
    store.applyNewestPage(
        MadeUp.timelinePage(
            [MadeUp.messageItem("i20", second: 20), MadeUp.messageItem("i30", second: 30)],
            at: 101), of: chat)
    #expect(ids(store) == ["i20", "i30", "i40"])
    // An answer older than what the stream wrote does not take it back.
    store.applyNewestPage(
        MadeUp.timelinePage([MadeUp.messageItem("i20", second: 20)], at: 100), of: chat)
    #expect(ids(store) == ["i20", "i30", "i40"])
}
