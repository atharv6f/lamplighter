// The trial app's core: its launch arguments, a fixture's shell with the
// fixture's source, state, route and what only its views hold, the trial
// copy drawn as itself and linked again when it comes back, and a chat the
// trial copy deletes taking the shell home.

@testable import Core
import Foundation
import LinkRecords
import Ports
import TestKit
import Testing

private func json(_ value: some Encodable) -> String {
    String(decoding: (try? JSONEncoder().encode(value)) ?? Data(), as: UTF8.self)
}

private let capabilities = ["link", "sessions", Calls.questionAnswer.row.capability]

private func fixture(
    source: String, watcher: String, route: String = #""home""#, local: String = "{}"
) throws -> Fixture {
    let hello = MadeUp.hello(capabilities)
    let text = """
        {"screen": "Main", "route": \(route), "now": "2026-12-09T14:15:04Z",
         "source": "\(source)", "watcher": \(watcher), "hello": \(json(hello)),
         "records": {"status": \(json(MadeUp.status("serving")))},
         "local": \(local), "app": {"width": 1440, "height": 1012}}
        """
    return try JSONDecoder().decode(Fixture.self, from: Data(text.utf8))
}

/// The trial app's shell on the fixture, its clock standing at the fixture's time.
@MainActor private func fixtureShell(_ fixture: Fixture) -> TrialShell {
    TrialShell(fixture: fixture, clock: HandClock(startingAt: fixture.now.date))
}

@Test func onlyTheFixtureArgumentChangesHowTheTrialAppStarts() {
    #expect(trialLaunch([]) == .trialCopy)
    #expect(
        trialLaunch(["/made-up/Trial", "--fixture", "/made-up/main.json"])
            == .fixture(path: "/made-up/main.json"))
    #expect(trialLaunch(["/made-up/Trial", "--fixture"]) == .trialCopy)
    #expect(trialLaunch(["/made-up/Trial", "-NSDocumentRevisionsDebugMode", "YES"]) == .trialCopy)
    let tree = MadeUpTree(userNumber: 501, home: "/Users/made-up", temporary: "/private/tmp/m")
    #expect(trialCopySocket(files: tree) == "/Users/made-up/.lamplighter-trial/service.sock")
}

@Test func onlyTheTouchIDArgumentAsksTheMacsPromptOnAFixture() {
    #expect(trialAsksTouchID(["/made-up/Trial", "--fixture", "/made-up/a.json", "--touch-id"]))
    #expect(!trialAsksTouchID(["/made-up/Trial", "--fixture", "/made-up/a.json"]))
    #expect(!trialAsksTouchID(["/made-up/Trial", "--touch-id-later"]))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aFixturesShellDrawsItsSourceStateAndRoute()
    async throws
{
    let shell = fixtureShell(
        try fixture(source: "main", watcher: #""serving""#, route: #""jobs""#))
    #expect(shell.source.role == .trial)
    #expect(shell.navigation.current == .jobs)
    #expect(shell.frame.shell == .main)
    #expect(shell.frame.state == .serving)
    #expect(shell.frame.acts != nil)
    await shell.open(socket: "/made-up/fixture.sock")
    #expect(shell.source.store.facts != nil)
    #expect(shell.acts.maySend(Calls.questionAnswer.row))
}

@MainActor @Test func aFixturesShellHoldsWhatOnlyItsViewsHold() throws {
    let shell = fixtureShell(
        try fixture(
            source: "main", watcher: #""serving""#, route: #""memory""#,
            local: #"{"memory.adding": "A made-up fact."}"#))
    #expect(shell.frame.local == ["memory.adding": .string("A made-up fact.")])
}

@MainActor @Test func aReaderFixtureHasNoRunnerAndSaysWhenTheServiceWasLastAlive() throws {
    let since = "2026-12-09T13:02:00Z"
    let shell = fixtureShell(
        try fixture(source: "reader", watcher: #"{"not_running": {"since": "\#(since)"}}"#)
    )
    #expect(shell.frame.acts == nil)
    guard case .reader(let lastAlive) = shell.frame.shell else {
        Issue.record("Not drawn as the reader: \(shell.frame.shell)")
        return
    }
    #expect(lastAlive.date == ISO8601DateFormatter().date(from: since))
}

@MainActor @Test(.timeLimit(.minutes(1))) func theTrialCopyIsDrawnAsItselfOnceLinked() async {
    let transport = PipeTransport(listeningOn: ["/made-up/trial.sock"])
    let shell = TrialShell(
        transport: transport,
        clock: HandClock(startingAt: Date(timeIntervalSince1970: 1_796_854_504)),
        ids: CountingIds(), log: LogList(), presence: ScriptedPresence(), signer: KeysInMemory())
    #expect(shell.frame.state == .connecting)
    #expect(shell.frame.shell == .trial)
    #expect(shell.frame.acts != nil)
    async let opened: Void = shell.open(socket: "/made-up/trial.sock")
    let farEnd = await transport.nextFarEnd()
    let hello = await sentCall(farEnd)
    await farEnd.write(resultLine(callNumber(hello), MadeUp.hello(["link"], role: "trial")))
    // With no stream, the source reads the status, and is caught up once it is in.
    let status = await sentCall(farEnd)
    #expect(status["method"] == .string("status.get"))
    #expect(shell.frame.state == .catchingUp)
    await farEnd.write(
        resultLine(
            callNumber(status),
            StatusGetReturns(status: MadeUp.status("serving"), revs: [:], atPos: 1)))
    await opened
    #expect(shell.frame.state == .serving)
}

@MainActor @Test(.timeLimit(.minutes(1))) func theTrialAppLinksAgainWhenTheCopyComesBack() async {
    let path = "/made-up/trial.sock"
    let transport = PipeTransport(listeningOn: [path])
    let clock = HandClock(startingAt: Date(timeIntervalSince1970: 1_796_854_504))
    let shell = TrialShell(
        transport: transport, clock: clock, ids: CountingIds(), log: LogList(),
        presence: ScriptedPresence(), signer: KeysInMemory())
    async let opened: Void = shell.open(socket: path)
    let first = await transport.nextFarEnd()
    let hello = await sentCall(first)
    await first.write(resultLine(callNumber(hello), MadeUp.hello(["link"], role: "trial")))
    let status = await sentCall(first)
    await first.write(
        resultLine(
            callNumber(status),
            StatusGetReturns(status: MadeUp.status("serving"), revs: [:], atPos: 1)))
    await opened
    // The copy stops: the try straight after the drop finds no socket, and
    // the app waits a quarter of a second before the next.
    await transport.stopListening(on: path)
    await first.close()
    while clock.waitCount == 0 {
        await Task.yield()
    }
    // The copy starts again: the next try links.
    await transport.listen(on: path)
    clock.advance(by: 0.25)
    let second = await transport.nextFarEnd()
    #expect(await sentCall(second)["method"] == .string("link.hello"))
}

@MainActor @Test(.timeLimit(.minutes(1)))
func theTrialAppLinksAgainWhenTheCopyDropsBeforeAnsweringItsFirstReads() async {
    let path = "/made-up/trial.sock"
    let transport = PipeTransport(listeningOn: [path])
    let clock = HandClock(startingAt: Date(timeIntervalSince1970: 1_796_854_504))
    let shell = TrialShell(
        transport: transport, clock: clock, ids: CountingIds(), log: LogList(),
        presence: ScriptedPresence(), signer: KeysInMemory())
    async let opened: Void = shell.open(socket: path)
    let first = await transport.nextFarEnd()
    let hello = await sentCall(first)
    await first.write(resultLine(callNumber(hello), MadeUp.hello(["link"], role: "trial")))
    // The copy is killed with the status read still unanswered, as when a
    // kill lands while a run is on screen.
    #expect(await sentCall(first)["method"] == .string("status.get"))
    await first.close()
    await opened
    let second = await transport.nextFarEnd()
    #expect(await sentCall(second)["method"] == .string("link.hello"))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aSeenReplyOnTheTrialCopySendsItsReceipt() async {
    let path = "/made-up/trial.sock"
    let transport = PipeTransport(listeningOn: [path])
    let clock = HandClock(startingAt: Date(timeIntervalSince1970: 1_796_854_504))
    let shell = TrialShell(
        transport: transport, clock: clock, ids: CountingIds(), log: LogList(),
        presence: ScriptedPresence(), signer: KeysInMemory())
    async let opened: Void = shell.open(socket: path)
    let farEnd = await transport.nextFarEnd()
    let hello = await sentCall(farEnd)
    await farEnd.write(
        resultLine(callNumber(hello), MadeUp.hello(["link", "watch"], role: "trial")))
    let open = await sentCall(farEnd)
    #expect(open["method"] == .string("watch.open"))
    await farEnd.write(
        resultLine(
            callNumber(open), MadeUp.snapshot(head: 1, status: MadeUp.status("serving"))))
    // The reads the link opens are left unanswered; once the snapshot is
    // in, the copy is caught up.
    while shell.source.store.status == nil {
        await Task.yield()
    }
    shell.source.store.applyCaughtUp(WatchCaughtUpParams(pos: 1))
    let outId = OutId(rawValue: "made-up-out")
    shell.seen.rowsOnScreen(
        [DrawnRow(outId: outId, source: shell.source, place: .mainWindow)], drawnBy: "chat")
    let events = HandFiredEvents()
    let following = Task { await shell.followMacEvents(events) }
    // The link's reads wait on the same clock, so the tracker's wait is the
    // one that starts after the window can be seen.
    let waitsBefore = clock.waitCount
    await events.fire(.windowCanBeSeen)
    while clock.waitCount == waitsBefore {
        await Task.yield()
    }
    clock.advance(by: 1)
    // The reads the link opens go first; the receipt follows them, unasked.
    var receipt = await sentCall(farEnd)
    while receipt["method"] != .string("delivery.shown"), !receipt.isEmpty {
        receipt = await sentCall(farEnd)
    }
    guard case .object(let params) = receipt["params"] else {
        Issue.record("the receipt has no params")
        return
    }
    #expect(params["out_id"] == .string("made-up-out"))
    following.cancel()
    await farEnd.close()
    await opened
}

@MainActor @Test(.timeLimit(.minutes(1))) func aReplyOnTheTrialCopyCountsAsSeenForItsReceipt()
    async
{
    let clock = HandClock(startingAt: Date(timeIntervalSince1970: 1_796_854_504))
    let shell = TrialShell(
        transport: PipeTransport(listeningOn: []), clock: clock, ids: CountingIds(),
        log: LogList(), presence: ScriptedPresence(), signer: KeysInMemory())
    // The trial copy's pages are handed the tracker, as the owner's are.
    #expect(shell.frame.services.seen === shell.seen)
    let store = shell.source.store
    _ = store.applySnapshot(MadeUp.snapshot(head: 1, status: MadeUp.status("serving")))
    store.applyCaughtUp(WatchCaughtUpParams(pos: 1))
    let outId = OutId(rawValue: "made-up-out")
    shell.seen.rowsOnScreen(
        [DrawnRow(outId: outId, source: shell.source, place: .mainWindow)], drawnBy: "chat")
    let events = HandFiredEvents()
    let following = Task { await shell.followMacEvents(events) }
    // A reply counts as seen a second after the window can be seen.
    await events.fire(.windowCanBeSeen)
    while clock.waitCount == 0 {
        await Task.yield()
    }
    clock.advance(by: 1)
    while !shell.seen.isSeen(outId, from: shell.source) {
        await Task.yield()
    }
    #expect(shell.seen.isSeen(outId, from: shell.source))
    following.cancel()
}

@MainActor @Test func theTrialAppShowsDeveloperUntilItsSwitchHidesIt() {
    let shell = TrialShell(
        transport: PipeTransport(listeningOn: []),
        clock: HandClock(startingAt: Date(timeIntervalSince1970: 1_796_854_504)),
        ids: CountingIds(), log: LogList(), presence: ScriptedPresence(), signer: KeysInMemory())
    #expect(shell.switches.value(of: .showDeveloper))
    shell.switches.set(.showDeveloper, to: false)
    #expect(!shell.switches.value(of: .showDeveloper))
}

@MainActor @Test func theTrialCopysPanelsKnowTheHomeFolder() {
    // The delete and export panels offer "~/Lamplighter exports"; the copy
    // takes only a whole path.
    let shell = TrialShell(
        transport: PipeTransport(listeningOn: []),
        clock: HandClock(startingAt: Date(timeIntervalSince1970: 1_796_854_504)),
        ids: CountingIds(), log: LogList(), presence: ScriptedPresence(), signer: KeysInMemory(),
        homeFolder: "/Users/made-up")
    #expect(shell.frame.services.homeFolder == "/Users/made-up")
}

@MainActor @Test func aFixturesPanelsKnowTheHomeFolderWhenGiven() throws {
    // The trial app records a fixture's requests for the service to take
    // again; a folder sent as "~/Lamplighter exports" it refuses.
    let made = try fixture(source: "main", watcher: #""serving""#)
    let shell = TrialShell(
        fixture: made, clock: HandClock(startingAt: made.now.date), homeFolder: "/Users/made-up")
    #expect(shell.frame.services.homeFolder == "/Users/made-up")
}

@MainActor @Test(.timeLimit(.minutes(1))) func aFixturesActsFollowItsStateNotItsStore() async throws
{
    // The store says serving; the fixture draws safe mode, where an answer is refused.
    let shell = fixtureShell(try fixture(source: "main", watcher: #""safe_mode""#))
    await shell.open(socket: "/made-up/fixture.sock")
    #expect(WatcherState.linkedState(of: shell.source.store) == .serving)
    #expect(!shell.acts.maySend(Calls.questionAnswer.row))
}

@MainActor @Test(.timeLimit(.minutes(1))) func theTrialAppClosesAServiceOrReaderLink() async {
    for role in ["service", "reader"] {
        let transport = PipeTransport(listeningOn: ["/made-up/trial.sock"])
        let shell = TrialShell(
            transport: transport,
            clock: HandClock(startingAt: Date(timeIntervalSince1970: 1_796_854_504)),
            ids: CountingIds(), log: LogList(), presence: ScriptedPresence(),
            signer: KeysInMemory())
        async let opened: Void = shell.open(socket: "/made-up/trial.sock")
        let farEnd = await transport.nextFarEnd()
        let hello = await sentCall(farEnd)
        await farEnd.write(resultLine(callNumber(hello), MadeUp.hello(["link"], role: role)))
        await opened
        // The app closed its end: the far end reads no further line.
        #expect(await farEnd.readLine() == nil, "role \(role)")
        #expect(shell.frame.state == .connecting, "role \(role)")
    }
}

@MainActor @Test func theTrialShellWritesTestKitsMarkerToItsLogWhenItStarts() {
    let log = LogList()
    _ = TrialShell(
        transport: PipeTransport(listeningOn: []),
        clock: HandClock(startingAt: Date(timeIntervalSince1970: 1_796_854_504)),
        ids: CountingIds(), log: log, presence: ScriptedPresence(), signer: KeysInMemory())
    #expect(log.events.first == LogEvent(testKitMarker))
}

@MainActor @Test func theTrialAppsScreensReachNothingOnTheMac() throws {
    let shell = fixtureShell(try fixture(source: "main", watcher: #""serving""#))
    let services = shell.frame.services
    #expect(services.steps == nil)
    #expect(services.setUp == nil)
    #expect(services.keepHere == nil)
    #expect(services.seen == nil)
    #expect(services.trial == nil)
    #expect(services.alerting == nil)
    #expect(services.opener == nil)
    #expect(services.appVersion == "trial")
    // The switches are the trial app's own, and stay from frame to frame.
    shell.frame.services.switches.set(.showDeveloper, to: true)
    #expect(shell.frame.services.switches.value(of: .showDeveloper))
    #expect(shell.frame.services.switches === shell.switches)
}

@Test func aFixturesClockIsInTheSameZoneOnEveryMac() {
    let clock = FixtureClock(
        startingAt: Date(timeIntervalSince1970: 1_796_854_504),
        counting: HandClock(startingAt: Date(), zone: "Asia/Kolkata"))
    #expect(clock.zone() == "Atlantic/Reykjavik")
}

@MainActor @Test(.timeLimit(.minutes(1))) func aFixturesShellRecordsItsLinesIntoTheFileGiven()
    async throws
{
    let path = FileManager.default.temporaryDirectory
        .appendingPathComponent("book-\(UUID().uuidString).jsonl").path
    defer { try? FileManager.default.removeItem(atPath: path) }
    let made = try fixture(source: "main", watcher: #""serving""#)
    let shell = TrialShell(
        fixture: made, clock: HandClock(startingAt: made.now.date), recordingInto: path)
    await shell.open(socket: "/made-up/fixture.sock")
    let lines = try String(contentsOfFile: path, encoding: .utf8).split(separator: "\n")
    // The app's hello, then the fixture's answer to it.
    #expect(lines.first?.hasPrefix(#"{"from": "client", "line": {"#) == true)
    #expect(lines.first?.contains(#""method":"link.hello""#) == true)
    #expect(lines.dropFirst().first?.hasPrefix(#"{"from": "service""#) == true)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aChatTheTrialCopyDeletesTakesTheShellHome() async {
    let socket = "/made-up/trial.sock"
    let transport = PipeTransport(listeningOn: [socket])
    let shell = TrialShell(
        transport: transport,
        clock: HandClock(startingAt: Date(timeIntervalSince1970: 1_796_854_504)),
        ids: CountingIds(), log: LogList(), presence: ScriptedPresence(), signer: KeysInMemory())
    async let linked = shell.source.client.connect(path: socket)
    let farEnd = await transport.nextFarEnd()
    let hello = await sentCall(farEnd)
    await farEnd.write(
        resultLine(callNumber(hello), MadeUp.hello(["link", "watch"], role: "trial")))
    let open = await sentCall(farEnd)
    await farEnd.write(resultLine(callNumber(open), MadeUp.snapshot(head: 1)))
    _ = await linked
    let chat = SessionId(rawValue: "s1")
    shell.navigation.open(.chat(chat))
    let deleted = WatchChangesParams(
        pos: 2, at: Time(Date(timeIntervalSince1970: 1_796_854_504)),
        changes: [.sessionDeleted(SessionDeleted(session: chat))])
    await farEnd.write(
        Array(#"{"jsonrpc":"2.0","method":"watch.changes","params":\#(json(deleted))}"#.utf8)
            + [10])
    while shell.navigation.current != .home, !Task.isCancelled { await Task.yield() }
    #expect(shell.navigation.leftADeletedChat)
}
