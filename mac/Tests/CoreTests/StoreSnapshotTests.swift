// The store's first arrival on each connection: the snapshot of `watch.open`.

import Core
import LinkRecords
import TestKit
import Testing

@MainActor @Test func aFirstSnapshotFillsTheStoreAndSetsThePlace() {
    let store = Store()
    let chat = MadeUp.session("s1")
    let followUps = store.applySnapshot(
        MadeUp.snapshot(
            head: 40, status: MadeUp.status("safe_mode"),
            questions: [MadeUp.question("q1", session: "s1")],
            attention: [MadeUp.attention("a1")], waiting: [MadeUp.waiting("m1", session: chat)],
            revs: ["sessions": Rev(rawValue: "r1")]))
    #expect(followUps == [])
    #expect(store.status == MadeUp.status("safe_mode"))
    #expect(store.openQuestions.keys.map(\.rawValue) == ["q1"])
    #expect(store.attention == [MadeUp.attention("a1")])
    #expect(store.waiting.map(\.message.id.rawValue) == ["m1"])
    #expect(store.toldMarks == ["sessions": Rev(rawValue: "r1")])
    #expect(store.appliedPlace == 40)
    #expect(store.caughtUp == false)
}

@MainActor @Test func aWaitingMessagesSessionReachesTheSessions() {
    let store = Store()
    let chat = MadeUp.session("s-new")
    store.applySnapshot(MadeUp.snapshot(head: 3, waiting: [MadeUp.waiting("m1", session: chat)]))
    #expect(store.sessions[chat.id] == chat)
}

@MainActor @Test func aSnapshotAfterTheHeldPlaceReplacesWhatIsOpenAndKeepsThePlace() {
    let store = Store()
    store.applySnapshot(
        MadeUp.snapshot(
            head: 40, questions: [MadeUp.question("q1", session: "s1")],
            attention: [MadeUp.attention("a1")],
            waiting: [MadeUp.waiting("m1", session: MadeUp.session("s1"))],
            revs: ["sessions": Rev(rawValue: "r1"), "folders": Rev(rawValue: "f1")]))
    let followUps = store.applySnapshot(
        MadeUp.snapshot(
            head: 52, questions: [MadeUp.question("q2", session: "s1")],
            revs: ["sessions": Rev(rawValue: "r2")]))
    #expect(followUps == [])
    #expect(store.openQuestions.keys.map(\.rawValue) == ["q2"])
    #expect(store.attention == [])
    #expect(store.waiting == [])
    // The session a waiting message brought stays: a read never removes a row.
    #expect(store.sessions.keys.map(\.rawValue) == ["s1"])
    #expect(store.toldMarks == ["sessions": Rev(rawValue: "r2"), "folders": Rev(rawValue: "f1")])
    // The changes after the held place come next on the stream.
    #expect(store.appliedPlace == 40)
}

@MainActor @Test(arguments: [(startOver: true, head: 52), (startOver: false, head: 30)])
func aSnapshotThatStartsOverOrWentBackDropsEverything(startOver: Bool, head: Pos) {
    let store = Store()
    store.applySnapshot(
        MadeUp.snapshot(
            head: 40, waiting: [MadeUp.waiting("m1", session: MadeUp.session("s1"))],
            revs: ["folders": Rev(rawValue: "f1")]))
    store.applyRead(
        KeyListReturns(keys: [MadeUp.key("k1")], anchors: [], proofs: [.signature], atPos: 41))
    let followUps = store.applySnapshot(
        MadeUp.snapshot(
            head: head, startOver: startOver, questions: [MadeUp.question("q9", session: "s9")]))
    #expect(followUps == [.everyScreenReadsAgain])
    #expect(store.sessions.isEmpty)
    #expect(store.toldMarks.isEmpty)
    #expect(store.enrolledKeys == nil)
    #expect(store.keyProofs == nil)
    #expect(store.openQuestions.keys.map(\.rawValue) == ["q9"])
    #expect(store.appliedPlace == head)
}
