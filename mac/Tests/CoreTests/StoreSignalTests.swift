// The stream's signals, each row of the store's table of arrivals for them.

import Core
import LinkRecords
import TestKit
import Testing

@MainActor @Test func eachSignalReplacesItsOneRow() {
    let store = Store()
    store.applySnapshot(MadeUp.snapshot(head: 5))
    var followUps: [StoreFollowUp] = []
    followUps += store.applySignal(.status(StatusSignal(status: MadeUp.status("safe_mode"))))
    followUps += store.applySignal(
        .collection(
            CollectionSignal(name: CollectionName(rawValue: "jobs"), rev: Rev(rawValue: "j2"))))
    followUps += store.applySignal(
        .queue(QueueSignal(session: SessionId(rawValue: "s1"), ahead: 2)))
    followUps += store.applySignal(
        .queue(QueueSignal(session: SessionId(rawValue: "s1"), ahead: 0)))
    followUps += store.applySignal(.operation(OperationSignal(operation: MadeUp.operation("o1"))))
    followUps += store.applySignal(
        .operation(OperationSignal(operation: MadeUp.operation("o1", state: "done"))))
    #expect(followUps == [])
    #expect(store.status == MadeUp.status("safe_mode"))
    #expect(store.toldMarks == ["jobs": Rev(rawValue: "j2")])
    #expect(store.placesInLine == [SessionId(rawValue: "s1"): 0])
    #expect(
        store.operations[OperationId(rawValue: "o1")]?.state == OperationState(rawValue: "done"))
}

@MainActor @Test func aWaitingSignalReplacesTheWholeSetAndBringsItsSessions() {
    let store = Store()
    let first = MadeUp.session("s1")
    let second = MadeUp.session("s2")
    store.applySnapshot(MadeUp.snapshot(head: 5, waiting: [MadeUp.waiting("m1", session: first)]))
    store.applySignal(.waiting(WaitingSignal(messages: [MadeUp.waiting("m2", session: second)])))
    #expect(store.waiting.map(\.message.id.rawValue) == ["m2"])
    #expect(store.sessions[second.id] == second)
}

@MainActor @Test func aWaitingSignalBringsASessionReadAheadOfTheStream() {
    let store = Store()
    store.applySnapshot(MadeUp.snapshot(head: 5))
    // The chat was opened while another chat's run filled the log: its read
    // answered from place 9, and the stream has applied only place 5.
    let idle = MadeUp.session("s2", with: ["state": .string("idle")])
    store.applyRead(SessionGetReturns(session: idle, atPos: 9))
    let waits = MadeUp.session("s2", with: ["state": .string("waiting")])
    store.applySignal(.waiting(WaitingSignal(messages: [MadeUp.waiting("m2", session: waits)])))
    #expect(store.sessions[idle.id]?.state == .waiting)
    // A read sent after the signal answers from a newer place still.
    store.applyRead(SessionGetReturns(session: idle, atPos: 10))
    #expect(store.sessions[idle.id]?.state == .idle)
}

@MainActor @Test func aDroppedSignalReadsAgainWhatAMissedSignalCouldHaveTold() {
    let store = Store()
    #expect(
        store.applySignal(.dropped(DroppedSignal()))
            == [
                .readAgain(Calls.statusGet.row), .readAgain(Calls.operationList.row),
                .readAgain(Calls.sessionWaiting.row),
            ])
}

@MainActor @Test func aSignalOfAnUnknownKindIsSkipped() {
    let store = Store()
    store.applySnapshot(MadeUp.snapshot(head: 5))
    #expect(store.applySignal(.unknown(kind: "made_up")) == [])
    #expect(store.status == MadeUp.status())
}
