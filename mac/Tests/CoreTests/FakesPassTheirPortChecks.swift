// Each fake in TestKit passes the same checks as the Mac adapter of its port,
// so a test that runs on a fake tells the truth about the adapter.

import Foundation
import PortChecks
import Ports
import TestKit
import Testing

extension PipeFarEnd: FarEnd {}

@Test(.timeLimit(.minutes(1))) func thePipeTransportPassesTheTransportChecks() async {
    let transport = PipeTransport(listeningOn: ["/made-up/service.sock"])
    await checkLineTransport(
        LineTransportSetup(
            transport: transport, openPath: "/made-up/service.sock",
            closedPath: "/made-up/nothing.sock",
            farEnd: { await transport.nextFarEnd() }))
}

@Test(.timeLimit(.minutes(1))) func theHandClockPassesTheClockChecks() async {
    let clock = HandClock(startingAt: Date(timeIntervalSince1970: 1_796_854_504))
    await checkClock(clock) { seconds in
        // A wait must be waiting before the clock moves past its time.
        while clock.waitCount == 0 && seconds >= 0.05 {
            await Task.yield()
        }
        clock.advance(by: seconds)
    }
}

@Test func theCountingIdsPassTheIdChecks() {
    checkIdSource(CountingIds())
}

@Test func theLogListPassesTheLogChecks() {
    let log = LogList()
    checkEventLog(log)
    #expect(log.events.count == 2)
}

@Test func theHandClockMovesOnlyWhenMoved() {
    let start = Date(timeIntervalSince1970: 1_796_854_504)
    let clock = HandClock(startingAt: start)
    #expect(clock.now() == start)
    clock.advance(by: 90)
    #expect(clock.now() == start.addingTimeInterval(90))
    #expect(clock.elapsed() == 90)
    clock.setWallClock(to: start)
    #expect(clock.elapsed() == 90)
}

@Test func theCountingIdsCount() {
    let ids = CountingIds()
    #expect([ids.newId(), ids.newId()] == ["made-up-id-1", "made-up-id-2"])
}

@Test(.timeLimit(.minutes(1))) func theScriptedCommandsPassTheCommandChecks() async {
    let clock = HandClock(startingAt: Date(timeIntervalSince1970: 1_796_854_504))
    let runner = ScriptedCommands(
        clock: clock,
        programs: [
            "/made-up/echo": .echoes,
            "/made-up/fail": .exits(code: 3, output: Array("out".utf8), errorBytes: 5),
            "/made-up/hang": .hangs,
        ])
    func command(_ program: String) -> Command {
        Command(program: program, arguments: [], folder: "/made-up", environment: [:])
    }
    await checkCommandRunner(
        CommandRunnerSetup(
            runner: runner, echo: command("/made-up/echo"), fail: command("/made-up/fail"),
            hang: command("/made-up/hang"), missing: command("/made-up/nothing"),
            passTime: { seconds in
                // The run must be waiting on the clock before it moves.
                while clock.waitCount == 0 {
                    await Task.yield()
                }
                clock.advance(by: seconds)
            }))
}

@Test func theMadeUpTreePassesTheFileChecks() {
    let tree = MadeUpTree(
        userNumber: 501, home: "/Users/made-up", temporary: "/private/var/folders/made-up/T")
    tree.add(
        PathFacts(
            path: "/Users/made-up/scratch", kind: .folder, ownerNumber: 501, permissions: 0o755,
            accessListAllowsWriting: false))
    checkFileFacts(
        FileFactsSetup(
            facts: tree, scratch: "/Users/made-up/scratch",
            makeFile: { path in
                tree.add(
                    PathFacts(
                        path: path, kind: .file, ownerNumber: 501, permissions: 0o644,
                        accessListAllowsWriting: false))
            }))
}

@Test func theSettingsTablePassesTheSettingsChecks() {
    let table = SettingsTable()
    checkAppSettings { table }
}

@Test func theOpenListPassesTheOpenerChecks() async {
    let list = OpenList(settingsFile: "/Users/made-up/lamplighter.toml")
    await checkOpener(list, settingsFile: "/Users/made-up/lamplighter.toml") {
        await list.opened
    }
}

@Test func theScriptedCommandsKeepEveryStart() async {
    let runner = ScriptedCommands(
        clock: HandClock(startingAt: Date(timeIntervalSince1970: 1_796_854_504)),
        programs: ["/made-up/echo": .echoes])
    let command = Command(
        program: "/made-up/echo", arguments: ["--name", "made up"], folder: "/made-up",
        environment: ["HOME": "/Users/made-up"])
    _ = await runner.run(command, input: Array("typed".utf8), timeLimit: 10, outputCap: 100)
    _ = await runner.start(command, input: [], timeLimit: nil, lineCap: 100)
    #expect(
        await runner.starts == [
            ScriptedStart(command: command, input: Array("typed".utf8)),
            ScriptedStart(command: command, input: []),
        ])
}

@Test func theMadeUpTreeReportsWhatATestAdds() {
    let tree = MadeUpTree(userNumber: 501, home: "/Users/made-up", temporary: "/tmp/made-up")
    let link = PathFacts(
        path: "/Users/made-up/bin", kind: .link, ownerNumber: 502, permissions: 0o777,
        accessListAllowsWriting: true)
    tree.add(link)
    let facts = tree.facts(of: "/Users/made-up/bin/lamplighter")
    #expect(
        facts.map(\.path) == [
            "/Users/made-up/bin/lamplighter", "/Users/made-up/bin", "/Users/made-up", "/Users", "/",
        ])
    #expect(facts[1] == link)
    #expect(facts[3].ownerNumber == 0)
}

@Test func aTraceAddressNamesOnlyThisMac() {
    #expect(TraceAddress(port: 6006, path: "/").text == "http://127.0.0.1:6006/")
}
