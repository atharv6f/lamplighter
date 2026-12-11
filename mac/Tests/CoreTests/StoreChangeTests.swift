// The saved events after the snapshot, each row of the store's table of
// arrivals for `watch.changes` and `watch.caught_up`.

import Core
import Foundation
import LinkRecords
import TestKit
import Testing

private func event(_ pos: Pos, _ changes: Change...) -> WatchChangesParams {
    WatchChangesParams(
        pos: pos, at: Time(Date(timeIntervalSince1970: 1_796_854_504)), changes: changes)
}

private func questionItem(_ question: Question) -> Change {
    .item(ItemChange(session: question.session, item: .question(question)))
}

/// A store that had a snapshot at place 10, with one open question in "s1".
@MainActor private func storeAfterSnapshot() -> Store {
    let store = Store()
    store.applySnapshot(
        MadeUp.snapshot(head: 10, questions: [MadeUp.question("q1", session: "s1")]))
    return store
}

@MainActor @Test func changesAreAppliedInOrderAndMoveThePlace() {
    let store = storeAfterSnapshot()
    store.applyChanges(
        event(
            11, .session(SessionChange(session: MadeUp.session("s2"))),
            .run(RunChange(run: MadeUp.run("r1", session: "s2"))),
            .run(RunChange(run: MadeUp.run("r1", session: "s2", state: "ended")))))
    #expect(store.sessions[SessionId(rawValue: "s2")] == MadeUp.session("s2"))
    #expect(store.runs[RunId(rawValue: "r1")]?.state == RunState(rawValue: "ended"))
    #expect(store.appliedPlace == 11)
    #expect(store.caughtUp == false)
    store.applyCaughtUp(WatchCaughtUpParams(pos: 12))
    #expect(store.appliedPlace == 12)
    #expect(store.caughtUp)
    store.applyConnectionLost()
    #expect(store.caughtUp == false)
    #expect(store.appliedPlace == 12)
}

@MainActor @Test func anOlderChangeNeverOverwritesANewerOne() {
    let store = storeAfterSnapshot()
    store.applyChanges(
        event(20, .session(SessionChange(session: MadeUp.session("s2", kind: "coding")))))
    store.applyChanges(
        event(15, .session(SessionChange(session: MadeUp.session("s2", kind: "chat")))))
    #expect(
        store.sessions[SessionId(rawValue: "s2")]?.sessionKind == SessionKind(rawValue: "coding"))
}

@MainActor @Test func aSessionChangeWithNoQuestionClosesTheHeldOne() {
    let store = storeAfterSnapshot()
    store.applyChanges(
        event(11, .session(SessionChange(session: MadeUp.session("s1", question: "q1")))))
    #expect(store.openQuestions.count == 1)
    store.applyChanges(event(12, .session(SessionChange(session: MadeUp.session("s1")))))
    #expect(store.openQuestions.isEmpty)
}

@MainActor @Test func aReplayedQuestionFromBeforeTheSnapshotOpensAndClosesNothing() {
    let store = storeAfterSnapshot()
    store.applyChanges(
        event(
            7, questionItem(MadeUp.question("q-old", session: "s3")),
            questionItem(MadeUp.question("q1", session: "s1", ending: "answered")),
            .session(SessionChange(session: MadeUp.session("s1")))))
    #expect(store.openQuestions.keys.map(\.rawValue) == ["q1"])
    // The replay still updates the sessions.
    #expect(store.sessions[SessionId(rawValue: "s1")] == MadeUp.session("s1"))
}

@MainActor @Test func aQuestionAfterTheSnapshotOpensUntilItHasAnEnding() {
    let store = storeAfterSnapshot()
    store.applyChanges(event(11, questionItem(MadeUp.question("q2", session: "s2"))))
    #expect(store.openQuestions[QuestionId(rawValue: "q2")] != nil)
    store.applyChanges(
        event(12, questionItem(MadeUp.question("q2", session: "s2", ending: "answered"))))
    #expect(store.openQuestions[QuestionId(rawValue: "q2")] == nil)
    // A replay of the opening, after the closing was applied, does not open it.
    store.applyChanges(event(11, questionItem(MadeUp.question("q2", session: "s2"))))
    #expect(store.openQuestions[QuestionId(rawValue: "q2")] == nil)
}

@MainActor @Test func aNoticeIsKeptAndAKeyNoticeReadsTheKeysAgain() {
    let store = storeAfterSnapshot()
    let plain = store.applyChanges(event(11, .notice(NoticeChange(notice: MadeUp.notice("n1")))))
    #expect(plain == [])
    #expect(store.notices[ItemId(rawValue: "n1")] == MadeUp.notice("n1"))
    for kind in ["key_enrolled", "key_removed"] {
        let followUps = store.applyChanges(
            event(12, .notice(NoticeChange(notice: MadeUp.notice("n-\(kind)", kind: kind)))))
        #expect(followUps == [.readAgain(Calls.keyList.row)], "\(kind)")
    }
}

@MainActor @Test func aDeletedSessionTakesEverythingOfItsWith() {
    let store = Store()
    let chat = MadeUp.session("s1")
    let other = MadeUp.session("s2")
    store.applySnapshot(
        MadeUp.snapshot(
            head: 10, questions: [MadeUp.question("q1", session: "s1")],
            waiting: [MadeUp.waiting("m1", session: chat), MadeUp.waiting("m2", session: other)]))
    store.applyChanges(
        event(
            11, .run(RunChange(run: MadeUp.run("r1", session: "s1"))),
            .run(RunChange(run: MadeUp.run("r2", session: "s2")))))
    let followUps = store.applyChanges(event(12, .sessionDeleted(SessionDeleted(session: chat.id))))
    #expect(followUps == [.sessionDeleted(chat.id)])
    #expect(store.sessions.keys.map(\.rawValue) == ["s2"])
    #expect(store.runs.keys.map(\.rawValue) == ["r2"])
    #expect(store.openQuestions.isEmpty)
    #expect(store.waiting.map(\.message.id.rawValue) == ["m2"])
    // An older change for the deleted session does not bring it back.
    store.applyChanges(event(11, .session(SessionChange(session: chat))))
    #expect(store.sessions[chat.id] == nil)
}

@MainActor @Test func aChangeOfAnUnknownKindIsSkipped() {
    let store = storeAfterSnapshot()
    let followUps = store.applyChanges(
        event(11, .unknown(kind: "made_up"), .session(SessionChange(session: MadeUp.session("s2"))))
    )
    #expect(followUps == [])
    #expect(store.sessions.count == 1)
    #expect(store.appliedPlace == 11)
}
