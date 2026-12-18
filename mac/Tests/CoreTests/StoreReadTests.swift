// The answers to the base reads, and the rule that an old answer never
// overwrites a newer one, both ways.

import Core
import Foundation
import LinkRecords
import TestKit
import Testing

private func changes(_ pos: Pos, _ changes: Change...) -> WatchChangesParams {
    WatchChangesParams(
        pos: pos, at: Time(Date(timeIntervalSince1970: 1_796_854_504)), changes: changes)
}

private func page(_ sessions: Session..., at place: Pos) -> SessionListReturns {
    SessionListReturns(sessions: sessions, next: nil, atPos: place)
}

@MainActor @Test func aReadReplacesARowOnlyWhenNoNewerPlaceWroteIt() {
    let store = Store()
    store.applySnapshot(MadeUp.snapshot(head: 10))
    store.applyChanges(
        changes(20, .session(SessionChange(session: MadeUp.session("s1", kind: "coding")))))
    store.applyRead(page(MadeUp.session("s1", kind: "chat"), at: 15))
    #expect(
        store.sessions[SessionId(rawValue: "s1")]?.sessionKind == SessionKind(rawValue: "coding"))
    store.applyRead(SessionGetReturns(session: MadeUp.session("s1", kind: "review"), atPos: 25))
    #expect(
        store.sessions[SessionId(rawValue: "s1")]?.sessionKind == SessionKind(rawValue: "review"))
    // And the other way: a change older than the read is not applied.
    store.applyChanges(
        changes(22, .session(SessionChange(session: MadeUp.session("s1", kind: "chat")))))
    #expect(
        store.sessions[SessionId(rawValue: "s1")]?.sessionKind == SessionKind(rawValue: "review"))
}

@MainActor @Test func aReadNeitherRemovesARowNorBringsBackADeletedOne() {
    let store = Store()
    store.applySnapshot(MadeUp.snapshot(head: 10))
    store.applyRead(page(MadeUp.session("s1"), MadeUp.session("s2"), at: 10))
    store.applyChanges(
        changes(12, .sessionDeleted(SessionDeleted(session: SessionId(rawValue: "s1")))))
    store.applyRead(page(MadeUp.session("s1"), at: 11))
    #expect(store.sessions.keys.map(\.rawValue) == ["s2"])
}

@MainActor @Test func whatNeedsTheOwnerAndWhatWaitsStayTheSnapshotsUntilCaughtUp() {
    let store = Store()
    let chat = MadeUp.session("s1")
    store.applySnapshot(MadeUp.snapshot(head: 10, attention: [MadeUp.attention("a1")]))
    store.applyRead(AttentionListReturns(entries: [], rev: Rev(rawValue: "r"), atPos: 10))
    store.applyRead(
        SessionWaitingReturns(messages: [MadeUp.waiting("m1", session: chat)], atPos: 10))
    #expect(store.attention == [MadeUp.attention("a1")])
    #expect(store.waiting == [])
    store.applyCaughtUp(WatchCaughtUpParams(pos: 10))
    store.applyRead(AttentionListReturns(entries: [], rev: Rev(rawValue: "r"), atPos: 10))
    store.applyRead(
        SessionWaitingReturns(messages: [MadeUp.waiting("m1", session: chat)], atPos: 10))
    #expect(store.attention == [])
    #expect(store.waiting.map(\.message.id.rawValue) == ["m1"])
    #expect(store.sessions[chat.id] == chat)
}

@MainActor @Test func aSourceWithNoStreamTakesWhatItReads() {
    let store = Store()
    store.applyRead(
        AttentionListReturns(entries: [MadeUp.attention("a1")], rev: Rev(rawValue: "r"), atPos: 3))
    #expect(store.attention == [MadeUp.attention("a1")])
}

@MainActor @Test func theOtherBaseReadsFillTheirTables() {
    let store = Store()
    let folder = Folder(id: FolderId(rawValue: "f1"), name: "made-up folder", sessions: 2)
    store.applyRead(FolderListReturns(folders: [folder], rev: Rev(rawValue: "r"), atPos: 1))
    store.applyRead(FolderListReturns(folders: [], rev: Rev(rawValue: "r2"), atPos: 2))
    #expect(store.folders.isEmpty)
    store.applyRead(
        OperationListReturns(
            operations: [MadeUp.operation("o1")], rev: Rev(rawValue: "r"), atPos: 2))
    store.applyRead(NoticeListReturns(notices: [MadeUp.notice("n1")], next: nil, atPos: 2))
    store.applyRead(
        StatusGetReturns(
            status: MadeUp.status("safe_mode"), revs: ["jobs": Rev(rawValue: "j1")], atPos: 2))
    #expect(store.operations.keys.map(\.rawValue) == ["o1"])
    #expect(store.notices.keys.map(\.rawValue) == ["n1"])
    #expect(store.status == MadeUp.status("safe_mode"))
    #expect(store.toldMarks == ["jobs": Rev(rawValue: "j1")])
}

@MainActor @Test func theEnrolledKeysFollowTheKeyReadsAndActs() {
    let store = Store()
    #expect(store.enrolledKeys == nil)
    #expect(store.keyProofs == nil)
    store.applyRead(
        KeyListReturns(keys: [MadeUp.key("k1")], anchors: [], proofs: [.signature], atPos: 1))
    #expect(store.keyProofs == [.signature])
    store.applyRead(KeyEnrollReturns(key: MadeUp.key("k2"), atPos: 2))
    store.applyRead(KeyEnrollReturns(key: MadeUp.key("k2"), atPos: 3))
    #expect(store.enrolledKeys?.map(\.id) == ["k1", "k2"])
    store.applyRead(KeyTookReturns(keys: [MadeUp.key("k2")], proofs: [.presence], atPos: 4))
    #expect(store.enrolledKeys?.map(\.id) == ["k2"])
    #expect(store.keyProofs == [.presence])
}
