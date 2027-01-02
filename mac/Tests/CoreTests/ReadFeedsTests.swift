// What feeds a read: an open screen's read goes again after an arrival that
// feeds it, at most once a second, and never for a closed screen.

@testable import Core
import Foundation
import LinkRecords
import TestKit
import Testing

private let today = ActivityBoardParams(day: Day(rawValue: "2026-12-11"))

private func boardAnswer(_ id: Int, at place: Pos) -> [UInt8] {
    resultLine(
        id,
        ActivityBoardReturns(
            upNext: [], running: [], needsYou: [], done: [], didNotRun: [], atPos: place))
}

/// Opens the activity board and answers its read.
@MainActor private func openBoard(_ rig: LoaderRig, _ farEnd: PipeFarEnd) async {
    async let opened: Void = rig.loader.open(Calls.activityBoard, today)
    let call = await sentCall(farEnd)
    await farEnd.write(boardAnswer(callNumber(call), at: 1))
    await opened
}

@MainActor @Test(.timeLimit(.minutes(1))) func aMarkThatFeedsAReadSendsItAgain() async {
    let rig = LoaderRig()
    let farEnd = await rig.connect()
    await openBoard(rig, farEnd)
    rig.loaderClock.advance(by: 1)
    rig.store.applyRead(
        StatusGetReturns(
            status: MadeUp.status(), revs: ["skills": Rev(rawValue: "s1")], atPos: 2))
    // The skills' mark does not feed the board.
    await rig.loader.arrived([])
    #expect(await rig.nextIsOnlyARead(farEnd))
    rig.store.applyRead(
        StatusGetReturns(
            status: MadeUp.status(), revs: ["attention": Rev(rawValue: "a1")], atPos: 3))
    async let arrived: Void = rig.loader.arrived([])
    let again = await sentCall(farEnd)
    #expect(again["method"] == .string("activity.board"))
    await farEnd.write(boardAnswer(callNumber(again), at: 3))
    await arrived
}

@MainActor @Test(.timeLimit(.minutes(1))) func aStatusSignalAndARunFeedTheBoard() async {
    let rig = LoaderRig()
    let farEnd = await rig.connect()
    await openBoard(rig, farEnd)
    for arrival in [ReadArrival.statusSignal, .run(MadeUp.run("r1", session: "s1"))] {
        rig.loaderClock.advance(by: 1)
        async let arrived: Void = rig.loader.arrived([arrival])
        let again = await sentCall(farEnd)
        #expect(again["method"] == .string("activity.board"))
        await farEnd.write(boardAnswer(callNumber(again), at: 2))
        await arrived
    }
    rig.loaderClock.advance(by: 1)
    await rig.loader.arrived([.notice(MadeUp.notice("n1"))])
    #expect(await rig.nextIsOnlyARead(farEnd))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aModelThatGoesOrComesBackReadsTheModelsAgain() async
{
    let rig = LoaderRig(capabilities: ["link", "models", "folders"])
    let farEnd = await rig.connect()
    func status(downSince: String?) -> Status {
        let since = downSince.map(Json.string) ?? .null
        let program: Json = .object(["name": .string("Local model"), "down_since": since])
        return MadeUp.status(with: ["state": .string("serving"), "programs": .array([program])])
    }
    func models(_ call: [String: Json]) -> [UInt8] {
        resultLine(
            callNumber(call),
            ModelListReturns(
                models: [], routes: [:], movedUp: 0, rev: Rev(rawValue: "a"), atPos: 1))
    }
    async let opened: Void = rig.loader.open(Calls.modelList, ModelListParams())
    let first = await sentCall(farEnd)
    await farEnd.write(models(first))
    await opened
    // The first status only says how the programs are.
    rig.store.applySignal(.status(StatusSignal(status: status(downSince: nil))))
    await rig.loader.arrived([.statusSignal])
    #expect(await rig.nextIsOnlyARead(farEnd))
    for downSince in ["2026-12-09T13:52:00Z", nil] {
        rig.loaderClock.advance(by: 1)
        rig.store.applySignal(.status(StatusSignal(status: status(downSince: downSince))))
        async let arrived: Void = rig.loader.arrived([.statusSignal])
        let again = await sentCall(farEnd)
        #expect(again["method"] == .string("model.list"))
        await farEnd.write(models(again))
        await arrived
    }
    // A status with the same programs, as at each step of a run, asks nothing.
    rig.loaderClock.advance(by: 1)
    await rig.loader.arrived([.statusSignal])
    #expect(await rig.nextIsOnlyARead(farEnd))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aFedReadGoesAgainAtMostOnceASecond() async {
    let rig = LoaderRig()
    let farEnd = await rig.connect()
    await openBoard(rig, farEnd)
    async let arrived: Void = rig.loader.arrived([.statusSignal])
    await rig.loaderWaits()
    rig.loaderClock.advance(by: 0.9)
    #expect(await rig.nextIsOnlyARead(farEnd))
    rig.loaderClock.advance(by: 0.1)
    let again = await sentCall(farEnd)
    await farEnd.write(boardAnswer(callNumber(again), at: 2))
    await arrived
}

@MainActor @Test(.timeLimit(.minutes(1))) func aClosedScreensReadIsNotFed() async {
    let rig = LoaderRig()
    let farEnd = await rig.connect()
    await openBoard(rig, farEnd)
    rig.loader.close(Calls.activityBoard, today)
    rig.loaderClock.advance(by: 1)
    await rig.loader.arrived([.statusSignal])
    #expect(await rig.nextIsOnlyARead(farEnd))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aRunsChangesAreFedByThatRunAndItsSession() async {
    let rig = LoaderRig()
    let farEnd = await rig.connect()
    rig.store.applyChanges(
        WatchChangesParams(
            pos: 1, at: Time(Date(timeIntervalSince1970: 1_796_854_504)),
            changes: [.run(RunChange(run: MadeUp.run("r1", session: "s1")))]))
    let params = RunChangesParams(run: RunId(rawValue: "r1"))
    async let opened: Void = rig.loader.open(Calls.runChanges, params)
    let call = await sentCall(farEnd)
    await farEnd.write(resultLine(callNumber(call), RunChangesReturns(changes: [], atPos: 1)))
    await opened
    let feeding: [ReadArrival] = [
        .run(MadeUp.run("r1", session: "s1")),
        .item(MadeUp.messageItem("i1", second: 1), in: SessionId(rawValue: "s1")),
    ]
    for arrival in feeding {
        rig.loaderClock.advance(by: 1)
        async let arrived: Void = rig.loader.arrived([arrival])
        let again = await sentCall(farEnd)
        #expect(again["method"] == .string("run.changes"))
        await farEnd.write(resultLine(callNumber(again), RunChangesReturns(changes: [], atPos: 2)))
        await arrived
    }
    rig.loaderClock.advance(by: 1)
    await rig.loader.arrived([
        .run(MadeUp.run("r2", session: "s1")),
        .item(MadeUp.messageItem("i2", second: 2), in: SessionId(rawValue: "s2")),
    ])
    #expect(await rig.nextIsOnlyARead(farEnd))
}

@MainActor @Test(.timeLimit(.minutes(1))) func whatAChatTookIsCountedAgainAsItsRunsGoOn()
    async throws
{
    let rig = LoaderRig(capabilities: ["link", "sessions", "usage"])
    let farEnd = await rig.connect()
    let answer = UsageChatReturns(
        created: [], sources: [],
        totals: UseTotals(cost: 0, unpricedCalls: 0, workMs: 0, waitedMs: 0, models: []),
        answers: [], more: 0, atPos: 1)
    let params = UsageChatParams(session: SessionId(rawValue: "s1"))
    async let opened: Void = rig.loader.open(Calls.usageChat, params)
    let call = await sentCall(farEnd)
    await farEnd.write(resultLine(callNumber(call), answer))
    await opened
    // A run of another chat changes nothing here.
    rig.loaderClock.advance(by: 1)
    await rig.loader.arrived([.run(MadeUp.run("r2", session: "s2"))])
    #expect(await rig.nextIsOnlyARead(farEnd))
    async let arrived: Void = rig.loader.arrived([.run(MadeUp.run("r1", session: "s1"))])
    let again = await sentCall(farEnd)
    #expect(again["method"] == .string("usage.chat"))
    await farEnd.write(resultLine(callNumber(again), answer))
    await arrived
}

@MainActor @Test(.timeLimit(.minutes(1))) func aStepIsFedByAnItemWithItsId() async {
    let rig = LoaderRig()
    let farEnd = await rig.connect()
    let params = RunStepParams(session: SessionId(rawValue: "s1"), step: ItemId(rawValue: "i1"))
    async let opened: Void = rig.loader.open(Calls.runStep, params)
    let call = await sentCall(farEnd)
    await farEnd.write(refusalLine(callNumber(call), kind: "invalid_input", reason: "no_such"))
    await opened
    rig.loaderClock.advance(by: 1)
    await rig.loader.arrived([
        .item(MadeUp.messageItem("i2", second: 1), in: SessionId(rawValue: "s1")),
        .item(MadeUp.messageItem("i1", second: 1), in: SessionId(rawValue: "s2")),
    ])
    #expect(await rig.nextIsOnlyARead(farEnd))
    async let arrived: Void = rig.loader.arrived([
        .item(MadeUp.messageItem("i1", second: 2), in: SessionId(rawValue: "s1"))
    ])
    let again = await sentCall(farEnd)
    #expect(again["method"] == .string("run.step"))
    await farEnd.write(refusalLine(callNumber(again), kind: "invalid_input", reason: "no_such"))
    await arrived
}

@MainActor @Test(.timeLimit(.minutes(1))) func theProtectionsAreFedByAKeyNotice() async {
    let rig = LoaderRig()
    let farEnd = await rig.connect()
    let params = ProtectionListParams()
    let answer = ProtectionListReturns(
        protections: [], notStopped: [], signedConfirmation: false, atPos: 1)
    async let opened: Void = rig.loader.open(Calls.protectionList, params)
    let call = await sentCall(farEnd)
    await farEnd.write(resultLine(callNumber(call), answer))
    await opened
    rig.loaderClock.advance(by: 1)
    await rig.loader.arrived([.notice(MadeUp.notice("n1"))])
    #expect(await rig.nextIsOnlyARead(farEnd))
    async let arrived: Void = rig.loader.arrived([
        .notice(MadeUp.notice("n2", kind: "key_removed"))
    ])
    let again = await sentCall(farEnd)
    #expect(again["method"] == .string("protection.list"))
    await farEnd.write(resultLine(callNumber(again), answer))
    await arrived
}

@MainActor @Test func whatTheJobsLastCameToIsReadAgainOnceOneOfTheirRunsWasSeen() throws {
    let row = try #require(readFeedRows.first { $0.read == "job.newest" })
    func feeds(_ arrival: ReadArrival) -> Bool { row.feeds(arrival, .object([:]), Store()) }
    let ofAJob: Json = .object([
        "job": .string("release-watch"), "kept_here": .bool(false), "rehearsal": .bool(false),
    ])
    let ran = MadeUp.run("r1", session: "s1", with: ["state": .string("ended"), "job": ofAJob])
    #expect(feeds(.run(ran)))
    #expect(feeds(.marksMoved(["job_runs"])))
    #expect(!feeds(.run(MadeUp.run("r2", session: "s2"))))
    #expect(!feeds(.marksMoved(["sessions"])))
}

@Test func everyFedReadIsAReadAndOnlyTheModelsAreACollectionsOwn() {
    let names = readFeedRows.map(\.read)
    let reads = Set(Calls.all.filter { $0.kind == .read }.map(\.name))
    #expect(names.count == Set(names).count)
    #expect(Set(names).isSubset(of: reads))
    #expect(Set(names).intersection(collectionRows.map(\.read)) == ["model.list"])
    #expect(names.count == 41)
}
