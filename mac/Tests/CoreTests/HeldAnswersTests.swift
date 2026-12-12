// Answers held for reads, as a picture holds them: a read one fits is never
// sent, its screens have the answer at once, a read that fills the store is
// not held, and a list that fills the store is held as where it ends.

import Core
import Foundation
import LinkRecords
import TestKit
import Testing

private let run = RunChangesParams(run: RunId(rawValue: "r1"))
private let changes = RunChangesReturns(changes: [], atPos: 7)

private func json(_ value: some Encodable) -> Json {
    (try? JSONDecoder().decode(Json.self, from: JSONEncoder().encode(value))) ?? .null
}

private func held(_ answer: HeldAnswer.Answer, params: [String: Json] = ["run": .string("r1")])
    -> HeldAnswer
{
    HeldAnswer(method: "run.changes", params: params, answer: answer)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aHeldReadIsAnsweredAndNeverSent() async {
    let rig = LoaderRig()
    let farEnd = await rig.connect()
    rig.loader.holdAnswers([held(.result(json(changes)))])
    // Its screens have the answer before they open it, as a picture drawn in
    // one pass does.
    #expect(rig.loader.state(Calls.runChanges, run) == .loaded(changes))
    await rig.loader.open(Calls.runChanges, run)
    #expect(rig.loader.state(Calls.runChanges, run) == .loaded(changes))
    // The next read sent is another: the held one was not.
    let other = SessionGetParams(session: SessionId(rawValue: "s1"))
    async let opened: Void = rig.loader.open(Calls.sessionGet, other)
    let call = await sentCall(farEnd)
    #expect(call["method"] == .string("session.get"))
    await farEnd.write(
        resultLine(callNumber(call), SessionGetReturns(session: MadeUp.session("s1"), atPos: 4)))
    await opened
}

@MainActor @Test func aHeldAnswerFitsTheReadsWhoseParamsHoldItsOwn() {
    let rig = LoaderRig()
    rig.loader.holdAnswers([held(.result(json(changes)))])
    #expect(
        rig.loader.state(Calls.runChanges, RunChangesParams(run: RunId(rawValue: "r2")))
            == .notAsked)
    // With no params it fits every read of its call.
    rig.loader.holdAnswers([held(.result(json(changes)), params: [:])])
    #expect(
        rig.loader.state(Calls.runChanges, RunChangesParams(run: RunId(rawValue: "r2")))
            == .loaded(changes))
}

@MainActor @Test func aHeldRefusalFailsANeverStaysLoadingAndAWrongAnswerDoesNotRead() {
    let rig = LoaderRig()
    let words = MarkedText(text: "made-up words", source: .harness, unseen: [], cut: false)
    let refusal = ErrorData(kind: .denied, effect: .none, reason: "made_up", message: words)
    rig.loader.holdAnswers([held(.refused(refusal))])
    #expect(rig.loader.state(Calls.runChanges, run) == .failed(.refused(refusal)))
    rig.loader.holdAnswers([held(.never)])
    #expect(rig.loader.state(Calls.runChanges, run) == .loading)
    rig.loader.holdAnswers([held(.result(.string("not a record")))])
    #expect(rig.loader.state(Calls.runChanges, run) == .failed(.notReadable))
}

@MainActor @Test func aHeldListIsItsOnePage() {
    let rig = LoaderRig()
    let params = JobRunsParams(job: JobId(rawValue: "j1"))
    let last = JobRunsReturns(occurrences: [], runs: [], rev: Rev(rawValue: "a"), atPos: 3)
    let more = JobRunsReturns(
        occurrences: [], runs: [], next: Cursor(rawValue: "c2"), rev: Rev(rawValue: "a"),
        atPos: 3)
    rig.loader.holdAnswers([
        HeldAnswer(method: "job.runs", params: [:], answer: .result(json(last)))
    ])
    #expect(
        rig.loader.list(Calls.jobRuns, params) == .loaded(PagedList(pages: [last], more: .end)))
    rig.loader.holdAnswers([
        HeldAnswer(method: "job.runs", params: [:], answer: .result(json(more)))
    ])
    #expect(
        rig.loader.list(Calls.jobRuns, params) == .loaded(PagedList(pages: [more], more: .ready)))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aReadThatFillsTheStoreIsNotHeld() async {
    let rig = LoaderRig()
    let farEnd = await rig.connect()
    let params = SessionGetParams(session: SessionId(rawValue: "s1"))
    let answer = SessionGetReturns(session: MadeUp.session("s1"), atPos: 4)
    rig.loader.holdAnswers([
        HeldAnswer(method: "session.get", params: [:], answer: .result(json(answer)))
    ])
    #expect(rig.loader.state(Calls.sessionGet, params) == .notAsked)
    // It is sent, and its answer goes into the store.
    async let opened: Void = rig.loader.open(Calls.sessionGet, params)
    let call = await sentCall(farEnd)
    #expect(call["method"] == .string("session.get"))
    await farEnd.write(resultLine(callNumber(call), answer))
    await opened
    #expect(rig.store.sessions[SessionId(rawValue: "s1")] != nil)
}

@MainActor @Test(.timeLimit(.minutes(1)))
func aHeldListThatFillsTheStoreSaysWhereItEndsAndIsNeverSent() async {
    let rig = LoaderRig()
    let farEnd = await rig.connect()
    let params = NoticeListParams()
    rig.loader.holdAnswers([
        HeldAnswer(
            method: "notice.list", params: [:],
            answer: .result(.object(["notices": .array([]), "next": .null])))
    ])
    #expect(
        rig.loader.list(Calls.noticeList, params)
            == .loaded(PagedList(pages: [InTheStore()], more: .end)))
    await rig.loader.openList(Calls.noticeList, params)
    // The next read sent is another: the held list was not.
    let other = SessionGetParams(session: SessionId(rawValue: "s1"))
    async let opened: Void = rig.loader.open(Calls.sessionGet, other)
    let call = await sentCall(farEnd)
    #expect(call["method"] == .string("session.get"))
    await farEnd.write(
        resultLine(callNumber(call), SessionGetReturns(session: MadeUp.session("s1"), atPos: 4)))
    await opened
    rig.loader.holdAnswers([
        HeldAnswer(
            method: "notice.list", params: [:],
            answer: .result(.object(["notices": .array([]), "next": .string("c2")])))
    ])
    #expect(
        rig.loader.list(Calls.noticeList, params)
            == .loaded(PagedList(pages: [InTheStore()], more: .ready)))
}
