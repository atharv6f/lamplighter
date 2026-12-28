// A collection's two marks: a read when its screen opens only if the rows
// moved, a read again when a new mark is told, at most once a second, and
// a list that starts again when the collection moved between two pages.

import Core
import Foundation
import LinkRecords
import TestKit
import Testing

private let skills = SkillListParams()

private func skillsAnswer(_ id: Int, _ mark: String) -> [UInt8] {
    resultLine(id, SkillListReturns(skills: [], rev: Rev(rawValue: mark), atPos: 1))
}

private func runsPage(_ id: Int, _ mark: String, next: String?) -> [UInt8] {
    resultLine(
        id,
        JobRunsReturns(
            occurrences: [], runs: [], next: next.map(Cursor.init), rev: Rev(rawValue: mark),
            atPos: 1))
}

@MainActor private func tell(_ rig: LoaderRig, _ marks: [String: String]) {
    rig.store.applyRead(
        StatusGetReturns(
            status: MadeUp.status(), revs: marks.mapValues(Rev.init), atPos: 1))
}

/// Opens the skills' screen and answers its read with the mark given.
@MainActor private func openSkills(_ rig: LoaderRig, _ farEnd: PipeFarEnd, answering mark: String)
    async
{
    async let opened: Void = rig.loader.open(Calls.skillList, skills)
    let call = await sentCall(farEnd)
    #expect(call["method"] == .string("skill.list"))
    await farEnd.write(skillsAnswer(callNumber(call), mark))
    await opened
}

@MainActor @Test(.timeLimit(.minutes(1))) func aCollectionHeldAtTheToldMarkIsNotReadOnOpen()
    async
{
    let rig = LoaderRig()
    let farEnd = await rig.connect()
    tell(rig, ["skills": "r1"])
    await openSkills(rig, farEnd, answering: "r1")
    rig.loader.close(Calls.skillList, skills)
    await rig.loader.open(Calls.skillList, skills)
    #expect(await rig.nextIsOnlyARead(farEnd))
    // The rows kept while it was closed are on screen at once.
    #expect(
        rig.loader.state(Calls.skillList, skills)
            == .loaded(SkillListReturns(skills: [], rev: Rev(rawValue: "r1"), atPos: 1)))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aCollectionThatMovedWhileClosedIsReadOnOpen()
    async
{
    let rig = LoaderRig()
    let farEnd = await rig.connect()
    tell(rig, ["skills": "r1"])
    await openSkills(rig, farEnd, answering: "r1")
    rig.loader.close(Calls.skillList, skills)
    tell(rig, ["skills": "r2"])
    await rig.loader.arrived([])
    // Closed, it reads nothing when the mark moves; it reads when it opens.
    #expect(await rig.nextIsOnlyARead(farEnd))
    await openSkills(rig, farEnd, answering: "r2")
}

@MainActor @Test(.timeLimit(.minutes(1))) func withNoMarkToldEveryOpeningReads() async {
    let rig = LoaderRig()
    let farEnd = await rig.connect()
    await openSkills(rig, farEnd, answering: "r1")
    // With nothing to compare, the answer does not make it go again.
    #expect(await rig.nextIsOnlyARead(farEnd))
    #expect(rig.loaderClock.waitCount == 0)
    rig.loader.close(Calls.skillList, skills)
    await openSkills(rig, farEnd, answering: "r1")
}

@MainActor @Test(.timeLimit(.minutes(1))) func aNewMarkReadsAnOpenScreenAgainAtMostOnceASecond()
    async
{
    let rig = LoaderRig()
    let farEnd = await rig.connect()
    tell(rig, ["skills": "r1"])
    await openSkills(rig, farEnd, answering: "r1")
    tell(rig, ["skills": "r2"])
    async let changed: Void = rig.loader.arrived([])
    await rig.loaderWaits()
    rig.loaderClock.advance(by: 0.9)
    #expect(await rig.nextIsOnlyARead(farEnd))
    rig.loaderClock.advance(by: 0.1)
    let again = await sentCall(farEnd)
    #expect(again["method"] == .string("skill.list"))
    await farEnd.write(skillsAnswer(callNumber(again), "r2"))
    await changed
    // The same mark told again moves nothing.
    tell(rig, ["skills": "r2"])
    await rig.loader.arrived([])
    #expect(await rig.nextIsOnlyARead(farEnd))
}

@MainActor @Test(.timeLimit(.minutes(1))) func anAnswerOlderThanTheMarkToldIsReadAgain() async {
    let rig = LoaderRig()
    let farEnd = await rig.connect()
    tell(rig, ["skills": "r2"])
    await openSkills(rig, farEnd, answering: "r1")
    await rig.loaderWaits()
    rig.loaderClock.advance(by: 1)
    let again = await sentCall(farEnd)
    #expect(again["method"] == .string("skill.list"))
    await farEnd.write(skillsAnswer(callNumber(again), "r2"))
    #expect(await rig.nextIsOnlyARead(farEnd))
}

/// Deleting a thing moves the mark, and bringing it back may give the mark it
/// had before.
@MainActor @Test(.timeLimit(.minutes(1))) func aThingThatIsBackIsReadAgainAtTheMarkItHadBefore()
    async
{
    let rig = LoaderRig()
    let farEnd = await rig.connect()
    tell(rig, ["skills": "r1"])
    await openSkills(rig, farEnd, answering: "r1")
    rig.loaderClock.advance(by: 1)
    tell(rig, ["skills": "r2"])
    async let deleted: Void = rig.loader.arrived([])
    let gone = await sentCall(farEnd)
    await farEnd.write(refusalLine(callNumber(gone), kind: "invalid_input", reason: "no_such"))
    await deleted
    // Nothing moved since, so it isn't asked for again.
    rig.loaderClock.advance(by: 1)
    await rig.loader.arrived([])
    #expect(await rig.nextIsOnlyARead(farEnd))
    tell(rig, ["skills": "r1"])
    async let back: Void = rig.loader.arrived([])
    let again = await sentCall(farEnd)
    #expect(again["method"] == .string("skill.list"))
    await farEnd.write(skillsAnswer(callNumber(again), "r1"))
    await back
    guard case .loaded = rig.loader.state(Calls.skillList, skills) else {
        Issue.record("not back")
        return
    }
}

/// The thing came back while the service's "not here" was on its way.
@MainActor @Test(.timeLimit(.minutes(1))) func aThingBackBeforeTheRefusalLandsIsReadAgain() async {
    let rig = LoaderRig()
    let farEnd = await rig.connect()
    tell(rig, ["skills": "r1"])
    await openSkills(rig, farEnd, answering: "r1")
    rig.loaderClock.advance(by: 1)
    tell(rig, ["skills": "r2"])
    async let deleted: Void = rig.loader.arrived([])
    let gone = await sentCall(farEnd)
    tell(rig, ["skills": "r1"])
    await rig.loader.arrived([])
    rig.loaderClock.advance(by: 1)
    await farEnd.write(refusalLine(callNumber(gone), kind: "invalid_input", reason: "no_such"))
    await deleted
    let again = await sentCall(farEnd)
    #expect(again["method"] == .string("skill.list"))
    await farEnd.write(skillsAnswer(callNumber(again), "r1"))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aListOfAThingThatIsGoneIsAskedForOnce() async {
    let rig = LoaderRig()
    let farEnd = await rig.connect()
    tell(rig, ["job_runs": "r1"])
    let runs = JobRunsParams(job: JobId(rawValue: "j1"))
    async let opened: Void = rig.loader.openList(Calls.jobRuns, runs)
    let call = await sentCall(farEnd)
    await farEnd.write(refusalLine(callNumber(call), kind: "invalid_input", reason: "no_such"))
    await opened
    rig.loaderClock.advance(by: 1)
    await rig.loader.arrived([])
    #expect(await rig.nextIsOnlyARead(farEnd))
    #expect(rig.loaderClock.waitCount == 0)
}

@MainActor @Test(.timeLimit(.minutes(1))) func oneJobsRunsAreNotTakenForAnothers() async {
    let rig = LoaderRig()
    let farEnd = await rig.connect()
    tell(rig, ["job_runs": "r1"])
    for job in ["j1", "j2"] {
        let params = JobRunsParams(job: JobId(rawValue: job))
        async let opened: Void = rig.loader.openList(Calls.jobRuns, params)
        let call = await sentCall(farEnd)
        #expect(call["params"] == .object(["job": .string(job), "limit": .int(200)]))
        await farEnd.write(runsPage(callNumber(call), "r1", next: nil))
        await opened
    }
}

@MainActor @Test(.timeLimit(.minutes(1))) func aMarkThatMovesBetweenTwoPagesStartsTheListAgain()
    async
{
    let rig = LoaderRig()
    let farEnd = await rig.connect()
    let runs = JobRunsParams()
    async let opened: Void = rig.loader.openList(Calls.jobRuns, runs)
    let first = await sentCall(farEnd)
    await farEnd.write(runsPage(callNumber(first), "r1", next: "c1"))
    await opened
    async let more: Void = rig.loader.readMore(Calls.jobRuns, runs)
    let second = await sentCall(farEnd)
    await farEnd.write(runsPage(callNumber(second), "r2", next: "c2"))
    await more
    let again = await sentCall(farEnd)
    #expect(again["params"] == .object(["limit": .int(200)]))
    await farEnd.write(runsPage(callNumber(again), "r2", next: "c2"))
    #expect(await rig.nextIsOnlyARead(farEnd))
    guard case .loaded(let list) = rig.loader.list(Calls.jobRuns, runs) else {
        Issue.record("not loaded")
        return
    }
    #expect(list.pages.map(\.rev) == [Rev(rawValue: "r2")])
}

@MainActor @Test(.timeLimit(.minutes(1))) func aReadWithNoMarkIsHeldUnderTheMarkToldWhenSent()
    async
{
    let rig = LoaderRig()
    let farEnd = await rig.connect()
    let experiments = ExperimentListParams()
    tell(rig, ["experiments": "e1"])
    async let opened: Void = rig.loader.openList(Calls.experimentList, experiments)
    let call = await sentCall(farEnd)
    // A mark told while the read is on its way does not pass for the rows'.
    tell(rig, ["experiments": "e2"])
    await farEnd.write(
        resultLine(callNumber(call), ExperimentListReturns(experiments: [], atPos: 1)))
    await opened
    await rig.loaderWaits()
    rig.loaderClock.advance(by: 1)
    let again = await sentCall(farEnd)
    #expect(again["method"] == .string("experiment.list"))
    await farEnd.write(
        resultLine(callNumber(again), ExperimentListReturns(experiments: [], atPos: 2)))
    #expect(await rig.nextIsOnlyARead(farEnd))
    rig.loader.close(Calls.experimentList, experiments)
    await rig.loader.openList(Calls.experimentList, experiments)
    #expect(await rig.nextIsOnlyARead(farEnd))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aReconnectReadsOnlyTheCollectionsOnScreen() async {
    let rig = LoaderRig()
    var farEnd = await rig.connect()
    await openSkills(rig, farEnd, answering: "r1")
    rig.loader.close(Calls.skillList, skills)
    await farEnd.close()
    _ = await rig.client.waitForEnd()
    farEnd = await rig.connect()
    await rig.loader.reconnected()
    #expect(await rig.nextIsOnlyARead(farEnd))
}

@Test func everyCollectionsReadThatGivesAMarkSaysSo() throws {
    let records = try source(of: "LinkRecords/CallRecords.swift")
    let marked = try source(of: "Core/Reads/Collections.swift")
        .matches(of: /extension (\w+)Returns: MarkedAnswer/).map { String($0.1) }
    let giving = collectionRows.map { row in
        row.read.split(whereSeparator: { $0 == "." || $0 == "_" })
            .map { $0.prefix(1).uppercased() + $0.dropFirst() }.joined()
    }.filter { name in
        records.contains(
            try! Regex(#"public struct \#(name)Returns: [^{]*\{[^}]*?public let rev: Rev\n"#))
    }
    #expect(giving.count == 22)
    #expect(Set(giving) == Set(marked))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aScreenClosedWhileItsReadWaitsReadsNothing() async {
    let rig = LoaderRig()
    let farEnd = await rig.connect()
    tell(rig, ["skills": "r1"])
    await openSkills(rig, farEnd, answering: "r1")
    tell(rig, ["skills": "r2"])
    async let changed: Void = rig.loader.arrived([])
    await rig.loaderWaits()
    rig.loader.close(Calls.skillList, skills)
    rig.loaderClock.advance(by: 1)
    await changed
    #expect(await rig.nextIsOnlyARead(farEnd))
}
