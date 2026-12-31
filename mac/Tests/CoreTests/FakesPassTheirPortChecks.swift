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

@Test(.timeLimit(.minutes(1))) func theFixtureClockPassesTheClockChecks() async {
    let counting = HandClock(startingAt: Date(timeIntervalSince1970: 1_796_854_504))
    let clock = FixtureClock(
        startingAt: Date(timeIntervalSince1970: 1_796_000_000), counting: counting)
    await checkClock(clock) { seconds in
        while counting.waitCount == 0 && seconds >= 0.05 {
            await Task.yield()
        }
        counting.advance(by: seconds)
    }
}

@Test func theFixtureClockStartsAtTheFixturesTimeAndRuns() {
    let counting = HandClock(startingAt: Date(timeIntervalSince1970: 1_796_854_504))
    counting.advance(by: 300)
    let start = Date(timeIntervalSince1970: 1_796_000_000)
    let clock = FixtureClock(startingAt: start, counting: counting)
    #expect(clock.now() == start)
    #expect(clock.elapsed() == 0)
    counting.advance(by: 2)
    #expect(clock.now() == start.addingTimeInterval(2))
    #expect(clock.elapsed() == 2)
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

@Test(.timeLimit(.minutes(1))) func theScriptedPresencePassesThePresenceChecks() async {
    let presence = ScriptedPresence()
    await checkPresenceCheck(presence) {
        while await !presence.isAsking {
            await Task.yield()
        }
    }
    #expect(
        await presence.reasons
            == ["Made-up first reason", "Made-up second reason", "Made-up third reason"])
}

@Test(.timeLimit(.minutes(1))) func theKeysInMemoryPassTheKeyChecks() async {
    let keys = KeysInMemory(waitForOwner: true)
    await checkKeySigner(keys) {
        while await !keys.isAsking {
            await Task.yield()
        }
    }
    await checkKeySigner(KeysInMemory(possible: false)) {}
}

@Test(.timeLimit(.minutes(1))) func theScriptedFingerPassesTheFingerChecks() async {
    let finger = ScriptedFinger(keys: ["made-up-key"])
    await checkFingerWait(finger, key: "made-up-key") {
        while await !finger.isWaiting {
            await Task.yield()
        }
    }
    #expect(await finger.waits == 2)
    await checkFingerWait(ScriptedFinger(possible: false), key: nil) {}
}

@Test(.timeLimit(.minutes(1))) func theNotificationListPassesTheNotifierChecks() async {
    let allowed = NotificationList()
    await checkNotifier(allowed)
    #expect(await allowed.shown.isEmpty)
    await checkNotifier(NotificationList(ownerAnswers: .refused))
    await checkNotifier(NotificationList(ownerAnswers: .notPossible))
}

@Test(.timeLimit(.minutes(1))) func theHandFiredEventsPassTheEventChecks() async {
    let events = HandFiredEvents()
    await checkMacEvents(events) { await events.fire($0) }
}

@Test func theScriptedPresenceGivesItsScriptThenTheTestsAnswer() async {
    let presence = ScriptedPresence(answers: [.confirmedByTouchID, .cancelled])
    #expect(await presence.ask(reason: "one") == .confirmedByTouchID)
    #expect(await presence.ask(reason: "two") == .cancelled)
    let waiting = Task { await presence.ask(reason: "three") }
    while await !presence.isAsking {
        await Task.yield()
    }
    await presence.answer(.confirmedByPassword)
    #expect(await waiting.value == .confirmedByPassword)
}

@Test func theLoginItemInMemoryIsALoginItem() async {
    await checkLoginItem(LoginItemInMemory())
    await checkLoginItem(LoginItemInMemory(asksInSystemSettings: true))
    await checkLoginItem(LoginItemInMemory(.notPossible))
}

@Test func theHandPressedKeyIsPressedOnlyWhileTheAppListens() async {
    let key = HandPressedKey()
    await checkAnywhereKey(key)
    await key.press()
    await key.listen(true)
    await key.press()
    #expect(await key.nextPress())
    let another = Task { await key.nextPress() }
    another.cancel()
    #expect(await another.value == false)
}

@Test func theKeysInMemorySignWhatTheyAreGiven() async {
    let keys = KeysInMemory()
    guard case .made(let key) = await keys.makeKey() else {
        Issue.record("No key was made")
        return
    }
    #expect(key.id == String(repeating: "0", count: 63) + "1")
    #expect(
        await keys.sign(Array("text".utf8), withKey: key.id, reason: "Made-up reason")
            == .signed(Array("\(key.id):text".utf8)))
}

@Test func aKeyForgottenWhileTheOwnerIsAskedIsNotUsed() async {
    let keys = KeysInMemory(waitForOwner: true)
    guard case .made(let key) = await keys.makeKey() else {
        Issue.record("No key was made")
        return
    }
    let waiting = Task { await keys.sign([1], withKey: key.id, reason: "Made-up reason") }
    while await !keys.isAsking {
        await Task.yield()
    }
    await keys.forget(key: key.id)
    await keys.confirm()
    #expect(await waiting.value == .keyNotHeld)
}

@Test func theNotificationListKeepsWhatIsShownAndGivesClicks() async {
    let list = NotificationList()
    let text = NotificationText(title: "Made-up chat", body: nil, whenHidden: "Made-up kind")
    #expect(await list.show(text, token: "t1") == .notAllowed)
    #expect(await list.askPermission() == .allowed)
    #expect(await list.show(text, token: "t1") == .shown)
    #expect(await list.show(text, token: "t2") == .shown)
    await list.takeBack(token: "t1")
    #expect(await list.shown.map(\.token) == ["t2"])
    await list.click("t2")
    #expect(await list.nextClick() == "t2")
    #expect(await list.permissionAsks == 1)
}
