// The owner's app put together: the main socket in the home folder, the
// command where the build says, the steps asking the watcher whether the app
// is set up, and an act runner for the main source and the trial copy only,
// each sending only while its own source may, and the Mac's sleep reaching
// the watcher and both runners; the receipts of each source that takes acts,
// the switches as the Mac keeps them, and the notifications told of the
// place in front and bringing the window forward where a click points; the
// set-up's presses, kept for the run; the services each screen is handed;
// and a chat a source deletes taking the shell home.

@testable import Core
import Foundation
import LinkRecords
import Ports
import TestKit
import Testing

private let home = "/Users/made-up"
private let checkout = "/Users/made-up/Lamplighter"
private let trialFolder = "/Users/made-up/.lamplighter-trial"
private let trialSocket = trialFolder + "/service.sock"
private let built = BuiltWith(code: .checkout(checkout), appVersion: "0.0.1")
private let started = #"{"ok": true, "socket": "/Users/made-up/.lamplighter-trial/service.sock"}"#

private func folder(_ path: String, mode: Int = 0o755) -> PathFacts {
    PathFacts(
        path: path, kind: .folder, ownerNumber: 501, permissions: mode,
        accessListAllowsWriting: false)
}

/// The made-up tree, with no home folder in the user's record.
private struct NoHomeFolder: FileFacts {
    let tree: MadeUpTree
    func facts(of path: String) -> [PathFacts] { tree.facts(of: path) }
    func temporaryFolder() -> String { tree.temporaryFolder() }
    func homeFolder() -> String? { nil }
    func makeOwnerOnlyFolder(at path: String) -> FolderMaking { tree.makeOwnerOnlyFolder(at: path) }
    func removeFile(at path: String) -> FileRemoval { tree.removeFile(at: path) }
    func userNumber() -> Int { tree.userNumber() }
}

private func commandFile(_ built: BuiltWith) -> PathFacts {
    PathFacts(
        path: built.commandPath, kind: .file, ownerNumber: 501, permissions: 0o755,
        accessListAllowsWriting: false)
}

@MainActor private final class AppRig {
    let clock = HandClock(
        startingAt: Date(timeIntervalSince1970: 1_796_854_504), zone: "Europe/Lisbon")
    let tree: MadeUpTree
    let transport = PipeTransport(listeningOn: [trialSocket])
    let events = HandFiredEvents()
    let settings = SettingsTable()
    let notifier = NotificationList()
    let opener = OpenList(settingsFile: built.settingsFile(home: home))
    let loginItem = LoginItemInMemory()
    let anywhereKey = HandPressedKey()
    let commands: ScriptedCommands
    let app: OwnersApp

    init(
        commandThere: Bool = true, serviceHasRun: Bool = true, showsDeveloper: Bool = false,
        built: BuiltWith = built, agent: AgentInMemory? = nil,
        updater: VersionList? = nil
    ) {
        settings.set(.showDeveloper, to: showsDeveloper)
        tree = MadeUpTree(userNumber: 501, home: home, temporary: "/private/tmp/made-up")
        for path in [checkout, checkout + "/.venv", checkout + "/.venv/bin"] {
            tree.add(folder(path))
        }
        tree.add(folder(trialFolder, mode: 0o700))
        if serviceHasRun {
            tree.add(folder(home + "/.lamplighter", mode: 0o700))
            tree.add(
                PathFacts(
                    path: home + "/.lamplighter/heartbeat", kind: .file, ownerNumber: 501,
                    permissions: 0o600, accessListAllowsWriting: false))
        }
        if commandThere { tree.add(commandFile(built)) }
        commands = ScriptedCommands(
            clock: clock,
            programs: [
                built.commandPath: .exits(code: 0, output: Array(started.utf8), errorBytes: 0)
            ])
        app = OwnersApp(
            ports: AppPorts(
                transport: transport, clock: clock, ids: CountingIds(), log: LogList(),
                commands: commands, files: tree, presence: ScriptedPresence(),
                signer: KeysInMemory(), events: events,
                settings: settings, notifier: notifier, opener: opener, icons: IconList(),
                copies: CopyList(), documents: OpenedList(), loginItem: loginItem,
                anywhereKey: anywhereKey,
                installed: agent.map {
                    InstalledPorts(
                        number: 14, agent: $0, updater: updater, kept: KeptInMemory(),
                        place: PlaceInMemory())
                }),
            built: built)
    }
}

@MainActor @Test func theMainSocketIsInTheHomeFolderTheUsersRecordGives() {
    #expect(
        OwnersApp.mainSocket(files: AppRig().tree) == "/Users/made-up/.lamplighter/service.sock")
    #expect(
        OwnersApp.mainSocket(files: NoHomeFolder(tree: AppRig().tree))
            == "/.lamplighter/service.sock")
    #expect(built.commandPath == "/Users/made-up/Lamplighter/.venv/bin/lamplighter")
}

@MainActor @Test(.timeLimit(.minutes(1))) func theStepsAskTheWatcherWhetherTheAppIsSetUp() async {
    let rig = AppRig(commandThere: false)
    #expect(await rig.app.steps.run(.setupSettings, from: .main) == .notRun(.notFromThisSource))
    let running = Task { await rig.app.watcher.run() }
    while rig.app.watcher.state == .connecting, !Task.isCancelled {
        await Task.yield()
    }
    guard case .notSetUp = rig.app.watcher.state else {
        Issue.record("The watcher found the command: \(rig.app.watcher.state)")
        return
    }
    #expect(await rig.app.steps.run(.setupSettings, from: .main) != .notRun(.notFromThisSource))
    running.cancel()
}

@MainActor @Test(.timeLimit(.minutes(1))) func onlyTheMainSourceAndTheTrialCopyHaveARunner() async {
    let rig = AppRig()
    #expect(rig.app.acts(for: rig.app.main) === rig.app.acts)
    let other = Source(
        role: .reader, transport: rig.transport, clock: rig.clock, log: LogList(),
        appVersion: "0.0.1")
    #expect(rig.app.acts(for: other) == nil)
    #expect(rig.app.drawn.source === rig.app.main)
    #expect(rig.app.drawn.shell == .main)
    async let opened: Void = rig.app.trial.open()
    let farEnd = await rig.transport.nextFarEnd()
    let hello = await sentCall(farEnd)
    let capabilities = ["link", Calls.questionAnswer.row.capability]
    await farEnd.write(
        resultLine(callNumber(hello), MadeUp.hello(capabilities, role: "trial")))
    await opened
    guard let trial = rig.app.trial.source else {
        Issue.record("The trial copy did not open: \(rig.app.trial.state)")
        return
    }
    #expect(rig.app.drawn.source === trial)
    #expect(rig.app.drawn.shell == .trial)
    let runner = rig.app.acts(for: trial)
    #expect(runner != nil)
    #expect(runner !== rig.app.acts)
    #expect(rig.app.acts(for: trial) === runner)
    let act = Calls.questionAnswer.row
    #expect(runner?.maySend(act) == false)
    _ = trial.store.applySnapshot(MadeUp.snapshot(head: 1, status: MadeUp.status("serving")))
    trial.store.applyCaughtUp(WatchCaughtUpParams(pos: 1))
    #expect(runner?.maySend(act) == true)
    trial.store.applyConnectionLost()
    #expect(runner?.maySend(act) == false)
}

@MainActor @Test func eachRunnerSendsOnlyWhileItsOwnSourceMay() async {
    let rig = AppRig()
    let act = Calls.questionAnswer.row
    #expect(!rig.app.acts.maySend(act))
    let store = rig.app.main.store
    _ = store.applySnapshot(MadeUp.snapshot(head: 1, status: MadeUp.status("serving")))
    store.applyCaughtUp(WatchCaughtUpParams(pos: 1))
    // The main runner follows the watcher, which has not linked.
    #expect(!rig.app.acts.maySend(act))
    #expect(WatcherState.linkedState(of: store) == .serving)
    store.applyConnectionLost()
    #expect(WatcherState.linkedState(of: store) == .catchingUp)
}

@MainActor @Test func theShellDrawsTheTrialCopyThenTheReaderThenTheOwnersOwn() {
    let rig = AppRig()
    func made(_ role: LinkRole) -> Source {
        Source(
            role: role, transport: rig.transport, clock: rig.clock, log: LogList(),
            appVersion: "0.0.1")
    }
    let main = made(.service)
    let trial = made(.trial)
    let reader = made(.reader)
    let since = Time(Date(timeIntervalSince1970: 1_796_854_504))
    let notRunning = WatcherState.notRunning(since: since)
    let both = OwnersApp.drawn(
        main: main, trial: (.linked, trial), watcher: notRunning, reader: (.linked, reader))
    #expect(both.source === trial && both.shell == .trial)
    let readerOnly = OwnersApp.drawn(
        main: main, trial: (.opening, trial), watcher: notRunning, reader: (.linked, reader))
    #expect(readerOnly.source === reader && readerOnly.shell == .reader(lastAlive: since))
    let starting = OwnersApp.drawn(
        main: main, trial: (.off, nil), watcher: notRunning, reader: (.starting, reader))
    #expect(starting.source === main && starting.shell == .main)
    let serving = OwnersApp.drawn(
        main: main, trial: (.off, nil), watcher: .serving, reader: (.linked, reader))
    #expect(serving.source === main && serving.shell == .main)
}

@MainActor @Test(.timeLimit(.minutes(1))) func theMacsSleepReachesTheWatcherAndBothRunners() async {
    let rig = AppRig()
    async let opened: Void = rig.app.trial.open()
    let trialEnd = await rig.transport.nextFarEnd()
    let trialHello = await sentCall(trialEnd)
    await trialEnd.write(resultLine(callNumber(trialHello), MadeUp.hello(["link"], role: "trial")))
    await opened
    guard let trial = rig.app.trial.source, let trialRunner = rig.app.acts(for: trial) else {
        Issue.record("The trial copy did not open: \(rig.app.trial.state)")
        return
    }
    let mainControl = rig.app.acts.control(for: Calls.sessionRename)
    let trialControl = trialRunner.control(for: Calls.sessionRename)
    await rig.transport.listen(on: OwnersApp.mainSocket(files: rig.tree))
    let running = Task { await rig.app.watcher.run() }
    let farEnd = await rig.transport.nextFarEnd()
    let hello = await sentCall(farEnd)
    await farEnd.write(resultLine(callNumber(hello), MadeUp.hello(["link", "watch"])))
    let open = await sentCall(farEnd)
    await farEnd.write(resultLine(callNumber(open), MadeUp.snapshot(head: 1)))
    await Task.yield()
    let following = Task { await rig.app.followMacEvents() }
    await rig.events.fire(.willSleep)
    var close = await sentCall(farEnd)
    while !close.isEmpty, close["method"] != .string("watch.close") {
        close = await sentCall(farEnd)
    }
    #expect(close["method"] == .string("watch.close"))
    #expect(mainControl.sleptSincePress)
    #expect(trialControl.sleptSincePress)
    running.cancel()
    following.cancel()
}

@MainActor @Test(.timeLimit(.minutes(1))) func eachSourceThatTakesActsHasItsOwnReceipts() async {
    let rig = AppRig()
    let mainReceipts = rig.app.receipts(for: rig.app.main)
    #expect(mainReceipts != nil)
    #expect(rig.app.receipts(for: rig.app.main) === mainReceipts)
    let reader = Source(
        role: .reader, transport: rig.transport, clock: rig.clock, log: LogList(),
        appVersion: "0.0.1")
    #expect(rig.app.receipts(for: reader) == nil)
    async let opened: Void = rig.app.trial.open()
    let farEnd = await rig.transport.nextFarEnd()
    let hello = await sentCall(farEnd)
    await farEnd.write(resultLine(callNumber(hello), MadeUp.hello(["link"], role: "trial")))
    await opened
    guard let trial = rig.app.trial.source else {
        Issue.record("The trial copy did not open: \(rig.app.trial.state)")
        return
    }
    let trialReceipts = rig.app.receipts(for: trial)
    #expect(trialReceipts != nil)
    #expect(trialReceipts !== mainReceipts)
    #expect(rig.app.receipts(for: trial) === trialReceipts)
}

@MainActor @Test(.timeLimit(.minutes(1))) func theMacsEventsReachTheRowsSeen() async {
    let rig = AppRig()
    let store = rig.app.main.store
    _ = store.applySnapshot(MadeUp.snapshot(head: 1, status: MadeUp.status("serving")))
    store.applyCaughtUp(WatchCaughtUpParams(pos: 1))
    let outId = OutId(rawValue: "made-up-out")
    rig.app.seen.rowsOnScreen(
        [DrawnRow(outId: outId, source: rig.app.main, place: .mainWindow)], drawnBy: "chat")
    let following = Task { await rig.app.followMacEvents() }
    // The row counts as seen only once macOS says the window can be seen.
    await rig.events.fire(.windowCanBeSeen)
    await waitUntil { rig.clock.waitCount > 0 }
    rig.clock.advance(by: 1)
    await waitUntil { rig.app.seen.isSeen(outId, from: rig.app.main) }
    #expect(rig.app.seen.isSeen(outId, from: rig.app.main))
    following.cancel()
}

@MainActor @Test(.timeLimit(.minutes(1))) func theKeyFromAnyAppFollowsItsSwitch() async {
    let rig = AppRig()
    let following = Task { await rig.app.followAnywhereSwitch() }
    await waitUntil { await rig.anywhereKey.isListening }
    #expect(await rig.anywhereKey.isListening)
    rig.app.switches.set(.openFromAnyApp, to: false)
    await waitUntil { await !rig.anywhereKey.isListening }
    #expect(await !rig.anywhereKey.isListening)
    following.cancel()
}

@MainActor @Test(.timeLimit(.minutes(1))) func theKeyFromAnyAppOpensANewChat() async {
    let rig = AppRig()
    var broughtForward = 0
    rig.app.bringWindowForward = { broughtForward += 1 }
    rig.app.navigation.openTop(.jobs)
    await rig.anywhereKey.listen(true)
    let opening = Task { await rig.app.openOnAnywhereKey() }
    await rig.anywhereKey.press()
    await waitUntil { broughtForward == 1 }
    #expect(rig.app.navigation.current == .home)
    // Nothing can be asked before the set-up is done, so its page stays.
    rig.app.navigation.openTop(.setUp(.welcome))
    await rig.anywhereKey.press()
    await waitUntil { broughtForward == 2 }
    #expect(rig.app.navigation.current == .setUp(.welcome))
    opening.cancel()
}

@MainActor @Test func theSwitchesStartAsTheMacKeepsThem() {
    #expect(AppRig(showsDeveloper: true).app.switches.value(of: .showDeveloper))
    #expect(!AppRig().app.switches.value(of: .showDeveloper))
    let rig = AppRig()
    rig.app.switches.set(.showDeveloper, to: true)
    #expect(rig.settings.value(of: .showDeveloper))
}

@MainActor @Test(.timeLimit(.minutes(1))) func theNotificationsKnowThePlaceInFront() async {
    let rig = AppRig()
    rig.app.navigation.openTop(.jobs)
    let following = Task { await rig.app.followMacEvents() }
    let moving = Task { await rig.app.followFront() }
    await rig.events.fire(.windowCameToFront)
    await waitUntil { rig.app.alerting.front == .jobs }
    rig.app.navigation.openTop(.memory)
    await waitUntil { rig.app.alerting.front == .memory }
    await rig.events.fire(.windowLeftFront)
    await waitUntil { rig.app.alerting.front == nil }
    #expect(rig.app.alerting.front == nil)
    following.cancel()
    moving.cancel()
}

@MainActor @Test(.timeLimit(.minutes(1))) func aClickBringsTheWindowForwardWhereItPoints() async {
    let rig = AppRig()
    var broughtForward = 0
    rig.app.bringWindowForward = { broughtForward += 1 }
    rig.app.navigation.openTop(.jobs)
    let alerting = rig.app.alerting
    let running = Task { await alerting.run() }
    // A token of an earlier run of the app points home.
    await rig.notifier.click("a-token-of-an-earlier-run")
    await waitUntil { broughtForward == 1 }
    #expect(rig.app.navigation.current == .home)
    running.cancel()
}

@MainActor @Test func eachScreenIsHandedTheOwnersAppsServices() async {
    let rig = AppRig()
    let frame = rig.app.frame
    let services = frame.services
    #expect(services.steps === rig.app.steps)
    #expect(services.seen === rig.app.seen)
    #expect(services.switches === rig.app.switches)
    #expect(services.alerting === rig.app.alerting)
    #expect(services.setUp === rig.app.setUp)
    #expect(services.keepHere === rig.app.keepHere)
    // One key set-up for the run, so leaving the page never loses a key.
    #expect(services.keySetUp === rig.app.keySetUp)
    #expect(rig.app.frame.services.keySetUp === services.keySetUp)
    // One update for the run: a page opened again shows the one that runs.
    #expect(services.update === rig.app.update)
    #expect(rig.app.frame.services.update === services.update)
    #expect(services.appVersion == "0.0.1")
    #expect(services.ids.newId().hasPrefix("made-up-id-"))
    #expect(services.homeFolder == "/Users/made-up")
    #expect(frame.macZone() == "Europe/Lisbon")
    #expect(await services.opener?.showSettingsFile() == .opened)
    #expect(await services.reopenApp())
    #expect(
        await rig.opener.opened == ["/Users/made-up/Lamplighter/lamplighter.toml", "this app"])
}

@MainActor @Test func theReaderIsHandedNoRowsSeen() {
    let rig = AppRig()
    let since = Time(Date(timeIntervalSince1970: 1_796_854_504))
    #expect(rig.app.services(for: .reader(lastAlive: since)).seen == nil)
    #expect(rig.app.services(for: .trial).seen === rig.app.seen)
    // Only the main source's pages share the app's keep-here switch.
    #expect(rig.app.services(for: .reader(lastAlive: since)).keepHere == nil)
    #expect(rig.app.services(for: .trial).keepHere == nil)
    // And its key set-up: the key signs for the owner's own service alone.
    #expect(rig.app.services(for: .reader(lastAlive: since)).keySetUp == nil)
    #expect(rig.app.services(for: .trial).keySetUp == nil)
    // And the update, which neither may run.
    #expect(rig.app.services(for: .reader(lastAlive: since)).update == nil)
    #expect(rig.app.services(for: .trial).update == nil)
}

@MainActor @Test func aStepRunsAsTheShellDrawnAndAsSetUpOnItsPages() {
    let since = Time(Date(timeIntervalSince1970: 1_796_854_504))
    #expect(StepSource.of(.main, at: .home) == .main)
    #expect(StepSource.of(.main, at: .setUp(.welcome)) == .setUp)
    #expect(StepSource.of(.main, at: .setUp(.ready)) == .setUp)
    #expect(StepSource.of(.reader(lastAlive: since), at: .setUp(.welcome)) == .reader)
    #expect(StepSource.of(.trial, at: .setUp(.welcome)) == .trial)
    let rig = AppRig()
    rig.app.navigation.openTop(.setUp(.welcome))
    #expect(rig.app.frame.services.stepSource == .setUp)
}

@MainActor @Test(.timeLimit(.minutes(1))) func theTrialEntrySaysWhereTheTrialCopyIsAndOpensIt()
    async
{
    let rig = AppRig()
    guard let entry = rig.app.frame.services.trial else {
        Issue.record("The owner's app gave no trial entry")
        return
    }
    #expect(entry.state == .off)
    entry.open()
    let farEnd = await rig.transport.nextFarEnd()
    let hello = await sentCall(farEnd)
    await farEnd.write(resultLine(callNumber(hello), MadeUp.hello(["link"], role: "trial")))
    await waitUntil { rig.app.trial.state == .linked }
    #expect(rig.app.frame.services.trial?.state == .linked)
}

@MainActor @Test(.timeLimit(.minutes(1))) func setUpDoneSendsTheWatcherToLookAgain() async {
    let rig = AppRig(commandThere: false)
    let running = Task { await rig.app.watcher.run() }
    await waitUntil { rig.app.watcher.state != .connecting }
    guard case .notSetUp = rig.app.watcher.state else {
        Issue.record("The watcher found the command: \(rig.app.watcher.state)")
        return
    }
    rig.tree.add(
        PathFacts(
            path: built.commandPath, kind: .file, ownerNumber: 501, permissions: 0o755,
            accessListAllowsWriting: false))
    rig.app.frame.services.setUpDone()
    await waitUntil {
        if case .notSetUp = rig.app.watcher.state { return false }
        return true
    }
    if case .notSetUp = rig.app.watcher.state {
        Issue.record("The watcher stayed not set up")
    }
    running.cancel()
}

@MainActor @Test(.timeLimit(.minutes(1)))
func theSetUpWritesTheMacsZoneWhileNotSetUpAndSendsTheWatcherToLookAgain() async {
    let rig = AppRig(commandThere: false)
    let running = Task { await rig.app.watcher.run() }
    await waitUntil { rig.app.watcher.state != .connecting }
    guard case .notSetUp = rig.app.watcher.state else {
        Issue.record("The watcher found the command: \(rig.app.watcher.state)")
        return
    }
    rig.tree.add(
        PathFacts(
            path: built.commandPath, kind: .file, ownerNumber: 501, permissions: 0o755,
            accessListAllowsWriting: false))
    await rig.app.setUp.getStarted()
    let ran = await rig.commands.starts.map(\.command.arguments)
    #expect(
        ran.contains(["setup", "write", "--route", "this_mac_only", "--zone", "Europe/Lisbon"]))
    #expect(rig.app.navigation.current == .setUp(.checkMac))
    await waitUntil {
        if case .notSetUp = rig.app.watcher.state { return false }
        return true
    }
    if case .notSetUp = rig.app.watcher.state {
        Issue.record("The watcher stayed not set up")
    }
    running.cancel()
}

@MainActor @Test(.timeLimit(.minutes(1))) func theFirstSetUpPageOpensWhenTheAppIsNotSetUp() async {
    let rig = AppRig(commandThere: false)
    rig.app.navigation.openTop(.jobs)
    let following = Task { await rig.app.followSetUp() }
    let running = Task { await rig.app.watcher.run() }
    await waitUntil { rig.app.navigation.current == .setUp(.welcome) }
    #expect(rig.app.navigation.current == .setUp(.welcome))
    running.cancel()
    following.cancel()
}

@MainActor @Test(.timeLimit(.minutes(1))) func aNewMacOpensAtTheWelcomeBeforeTheWatcherAnswers()
    async
{
    #expect(AppRig().app.navigation.current == .home)
    let rig = AppRig(commandThere: false, serviceHasRun: false)
    #expect(rig.app.navigation.current == .setUp(.welcome))
    #expect(rig.app.isSettingUp)
    #expect(rig.app.watcher.state == .connecting)
    let following = Task { await rig.app.followSetUp() }
    let running = Task { await rig.app.watcher.run() }
    await waitUntil { rig.app.watcher.state != .connecting }
    for _ in 0..<100 { await Task.yield() }
    #expect(rig.app.navigation.current == .setUp(.welcome))
    running.cancel()
    following.cancel()
}

@MainActor @Test(.timeLimit(.minutes(1))) func aWelcomeOpenedByMistakeGivesWayToTheHomePage() async
{
    // The service runs, but has not had its first tick.
    let rig = AppRig(serviceHasRun: false)
    await rig.transport.listen(on: OwnersApp.mainSocket(files: rig.tree))
    let following = Task { await rig.app.followSetUp() }
    let running = Task { await rig.app.watcher.run() }
    let farEnd = await rig.transport.nextFarEnd()
    let hello = await sentCall(farEnd)
    #expect(rig.app.navigation.current == .setUp(.welcome))
    await farEnd.write(resultLine(callNumber(hello), MadeUp.hello(["link", "watch"])))
    let open = await sentCall(farEnd)
    await farEnd.write(
        resultLine(callNumber(open), MadeUp.snapshot(head: 1, status: MadeUp.status("serving"))))
    await waitUntil { rig.app.navigation.current == .home }
    #expect(rig.app.navigation.current == .home)
    running.cancel()
    following.cancel()
}

@MainActor @Test(.timeLimit(.minutes(1))) func aWelcomeGivesWayWhenTheServiceCannotBeAskedAbout()
    async
{
    // The command answers with a line that is not the service's state.
    let rig = AppRig(serviceHasRun: false)
    let following = Task { await rig.app.followSetUp() }
    let running = Task { await rig.app.watcher.run() }
    await waitUntil { rig.app.navigation.current == .home }
    #expect(rig.app.watcher.state == .connecting)
    #expect(rig.app.watcher.stateStepFailure != nil)
    #expect(rig.app.navigation.current == .home)
    running.cancel()
    following.cancel()
}

@MainActor @Test(.timeLimit(.minutes(1))) func aSetUpPageAlreadyOpenStays() async {
    let rig = AppRig(commandThere: false)
    let running = Task { await rig.app.watcher.run() }
    await waitUntil { rig.app.watcher.state != .connecting }
    rig.app.navigation.openTop(.setUp(.chooseModel))
    let following = Task { await rig.app.followSetUp() }
    for _ in 0..<100 { await Task.yield() }
    #expect(rig.app.navigation.current == .setUp(.chooseModel))
    running.cancel()
    following.cancel()
}

@MainActor @Test(.timeLimit(.minutes(1))) func aServiceThatDoesNotStartLeadsBackToTheWelcome() async
{
    let rig = AppRig(commandThere: false)
    rig.app.switches.set(.settingUp, to: true)
    rig.app.navigation.openTop(.setUp(.connectApps))
    let following = Task { await rig.app.followSetUp() }
    let running = Task { await rig.app.watcher.run() }
    await waitUntil { rig.app.navigation.current == .setUp(.welcome) }
    #expect(rig.app.navigation.current == .setUp(.welcome))
    #expect(rig.app.setUp.failure?.saying == .words(InstalledServiceWords.didNotStart))
    // The press there begins the set-up anew.
    #expect(!rig.app.switches.value(of: .settingUp))
    // It starts after all, found as the Mac wakes: the steps go on, since a
    // press would be refused.
    rig.tree.add(commandFile(built))
    await rig.transport.listen(on: OwnersApp.mainSocket(files: rig.tree))
    rig.app.watcher.tryAgain()
    await serve(await rig.transport.nextFarEnd(), needing: [])
    await waitUntil { rig.app.navigation.current != .setUp(.welcome) }
    #expect(rig.app.navigation.current == .setUp(.checkMac))
    #expect(rig.app.setUp.failure == nil)
    running.cancel()
    following.cancel()
}

/// What the app shows once the service answered which models it has and which
/// are on their way, opened at a route. The two are asked in either order.
@MainActor private func shownAfter(
    _ models: ModelListReturns, onTheirWay: [ModelDownload] = [], from route: Route,
    with rig: AppRig = AppRig()
) async -> Route {
    rig.app.navigation.openTop(route)
    let offering = Task { await rig.app.offerModels() }
    let socket = OwnersApp.mainSocket(files: rig.tree)
    await rig.transport.listen(on: socket)
    async let connected = rig.app.main.client.connect(path: socket)
    let farEnd = await rig.transport.nextFarEnd()
    let hello = await sentCall(farEnd)
    await farEnd.write(resultLine(callNumber(hello), MadeUp.hello(["link", "models"])))
    _ = await connected
    let again = Task { await rig.app.main.loader.reconnected() }
    let downloads = ModelDownloadsReturns(downloads: onTheirWay, rev: ModelsMadeUp.rev, atPos: 2)
    let answering = Task {
        while true {
            let read = await sentCall(farEnd)
            switch read["method"] {
            case .string("model.list"): await farEnd.write(resultLine(callNumber(read), models))
            case .string("model.downloads"):
                await farEnd.write(resultLine(callNumber(read), downloads))
            default: return
            }
        }
    }
    await offering.value
    again.cancel()
    answering.cancel()
    return rig.app.navigation.current
}

@MainActor @Test(.timeLimit(.minutes(1))) func aModelIsAskedForWhenNoneCanAnswer() async {
    let absent = Model(name: "local", onThisMac: true, priced: false, here: false, thinking: [])
    let none = ModelsMadeUp.models([absent], main: "local")
    #expect(await shownAfter(none, from: .home) == .setUp(.checkMac))
    // A page the owner opened stays.
    #expect(await shownAfter(none, from: .jobs) == .jobs)
    let some = ModelsMadeUp.models([ModelsMadeUp.local], main: "local")
    #expect(await shownAfter(some, from: .home) == .home)
}

@MainActor @Test(.timeLimit(.minutes(1))) func anOwnerWhoSkippedIsNotAskedAtTheNextStart() async {
    let absent = Model(name: "local", onThisMac: true, priced: false, here: false, thinking: [])
    let none = ModelsMadeUp.models([absent], main: "local")
    let skipped = AppRig()
    skipped.app.switches.set(.skippedModel, to: true)
    #expect(await shownAfter(none, from: .home, with: skipped) == .home)
    #expect(skipped.settings.value(of: .skippedModel))
    // Once there was a model, one that is lost is asked about.
    let some = ModelsMadeUp.models([ModelsMadeUp.local], main: "local")
    let had = AppRig()
    had.app.switches.set(.skippedModel, to: true)
    #expect(await shownAfter(some, from: .home, with: had) == .home)
    #expect(!had.settings.value(of: .skippedModel))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aModelOnItsWayIsNotAskedForAgain() async {
    let absent = Model(name: "local", onThisMac: true, priced: false, here: false, thinking: [])
    let none = ModelsMadeUp.models([absent], main: "local")
    #expect(
        await shownAfter(
            none, onTheirWay: [ModelsMadeUp.download(.downloading, model: "local")], from: .home)
            == .home)
    // One that failed, or another model's, brings no answer.
    #expect(
        await shownAfter(
            none, onTheirWay: [ModelsMadeUp.download(.failed, model: "local")], from: .home)
            == .setUp(.checkMac))
    #expect(
        await shownAfter(
            none, onTheirWay: [ModelsMadeUp.download(.downloading, model: "other")], from: .home)
            == .setUp(.checkMac))
}

/// Answers the app as a service that serves, with this needing the owner.
private func serve(_ farEnd: PipeFarEnd, needing attention: [AttentionEntry]) async {
    let hello = await sentCall(farEnd)
    await farEnd.write(resultLine(callNumber(hello), MadeUp.hello(["link", "watch"])))
    let open = await sentCall(farEnd)
    let snapshot = MadeUp.snapshot(
        head: 1, status: MadeUp.status("serving"), attention: attention)
    await farEnd.write(resultLine(callNumber(open), snapshot))
    await farEnd.write(
        Array(#"{"jsonrpc":"2.0","method":"watch.caught_up","params":{"pos":1}}"#.utf8) + [10])
}

/// The app started again with its set-up left at the apps, once the service
/// serves with this needing the owner.
@MainActor private func startedAgain(needing attention: [AttentionEntry]) async -> AppRig {
    let rig = AppRig()
    for step: AppSetting in [.settingUp, .setUpPastCheck, .setUpPastModel] {
        rig.app.switches.set(step, to: true)
    }
    #expect(!rig.app.isSettingUp)
    await rig.transport.listen(on: OwnersApp.mainSocket(files: rig.tree))
    let following = Task { await rig.app.followSetUp() }
    let running = Task { await rig.app.watcher.run() }
    let farEnd = await rig.transport.nextFarEnd()
    #expect(rig.app.navigation.current == .home, "the service has not answered")
    await serve(farEnd, needing: attention)
    await waitUntil { rig.app.watcher.state == .serving }
    for _ in 0..<100 { await Task.yield() }
    running.cancel()
    following.cancel()
    return rig
}

@MainActor @Test(.timeLimit(.minutes(1))) func aSetUpLeftPartWayGoesOnOnceTheServiceServes() async {
    let rig = await startedAgain(needing: [])
    #expect(rig.app.navigation.current == .setUp(.connectApps))
    #expect(rig.app.isSettingUp)
}

@MainActor @Test(.timeLimit(.minutes(1))) func whatNeedsTheOwnerIsNotCoveredByTheSetUp() async {
    let rig = await startedAgain(needing: [MadeUp.attention("a1")])
    #expect(rig.app.needsYouToday == 1)
    #expect(rig.app.navigation.current == .home)
}

@MainActor @Test func aStepOfferedLaterKeepsTheAppsOwnWindow() {
    let rig = AppRig()
    rig.app.navigation.openTop(.setUp(.chooseModel))
    #expect(!rig.app.isSettingUp)
    rig.app.navigation.openTop(.setUp(.welcome))
    #expect(rig.app.isSettingUp)
}

@MainActor @Test(.timeLimit(.minutes(1))) func thePanelIsDrawnFromTheMainSourceWithNoRowsSeen()
    async
{
    let rig = AppRig()
    rig.app.navigation.openTop(.setUp(.welcome))
    async let opened: Void = rig.app.trial.open()
    let farEnd = await rig.transport.nextFarEnd()
    let hello = await sentCall(farEnd)
    await farEnd.write(resultLine(callNumber(hello), MadeUp.hello(["link"], role: "trial")))
    await opened
    #expect(rig.app.drawn.shell == .trial)
    let panel = rig.app.panelFrame(navigation: Navigation(top: .menuBar))
    #expect(panel.source === rig.app.main)
    #expect(panel.shell == .main)
    #expect(panel.acts === rig.app.acts)
    #expect(panel.navigation.current == .menuBar)
    #expect(panel.services.seen == nil)
    #expect(panel.services.steps === rig.app.steps)
    #expect(panel.services.setUp === rig.app.setUp)
    #expect(panel.services.keepHere === rig.app.keepHere)
    #expect(panel.services.keySetUp === rig.app.keySetUp)
    #expect(panel.services.stepSource == .main)
}

/// Yields until the condition holds; the test's time limit ends a wait that
/// never does.
@MainActor private func waitUntil(_ condition: @MainActor () async -> Bool) async {
    while await !condition(), !Task.isCancelled {
        await Task.yield()
    }
}

@MainActor @Test(.timeLimit(.minutes(1))) func aChatTheServiceDeletesTakesTheShellHome() async {
    let rig = AppRig()
    async let opened: Void = rig.app.trial.open()
    let farEnd = await rig.transport.nextFarEnd()
    let hello = await sentCall(farEnd)
    await farEnd.write(
        resultLine(callNumber(hello), MadeUp.hello(["link", "watch"], role: "trial")))
    let open = await sentCall(farEnd)
    await farEnd.write(resultLine(callNumber(open), MadeUp.snapshot(head: 1)))
    await opened
    let chat = SessionId(rawValue: "s1")
    rig.app.navigation.open(.chat(chat))
    let deleted = WatchChangesParams(
        pos: 2, at: Time(Date(timeIntervalSince1970: 1_796_854_504)),
        changes: [.sessionDeleted(SessionDeleted(session: chat))])
    await farEnd.write(
        Array(#"{"jsonrpc":"2.0","method":"watch.changes","params":\#(encodedJSON(deleted))}"#.utf8)
            + [10])
    while rig.app.navigation.current != .home, !Task.isCancelled { await Task.yield() }
    #expect(rig.app.navigation.leftADeletedChat)
}

/// An installed app that knows of a new version, and its status as the service
/// says it.
@MainActor private func appWithANewVersion(_ list: VersionList, _ status: Status) -> AppRig {
    let rig = AppRig(agent: AgentInMemory(.on), updater: list)
    rig.app.main.store.status = status
    return rig
}

@MainActor @Test(.timeLimit(.minutes(1))) func aNewVersionWaitsUntilTheOwnerIsAway() async {
    let list = VersionList(.found(AppVersion(shown: "1.5", number: 15)))
    let rig = appWithANewVersion(list, MadeUp.status("serving"))
    let following = Task { await rig.app.followMacEvents() }
    let moving = Task { await rig.app.followFront() }
    await rig.events.fire(.windowCameToFront)
    await waitUntil { rig.app.alerting.front != nil }
    let keeping = Task { await rig.app.updates?.keepUpToDate() }
    await waitUntil { rig.clock.waitCount == 1 }
    rig.clock.advance(by: 3600)
    await waitUntil { rig.clock.waitCount == 1 }
    #expect(await list.installed.isEmpty)
    await rig.events.fire(.windowLeftFront)
    await waitUntil { rig.app.alerting.front == nil }
    rig.clock.advance(by: 540)
    await waitUntil { rig.clock.waitCount == 1 }
    #expect(await list.installed.isEmpty)
    rig.clock.advance(by: 60)
    await waitUntil { rig.clock.waitCount == 1 }
    #expect(await list.installed.count == 1)
    keeping.cancel()
    following.cancel()
    moving.cancel()
}

@MainActor
@Test(
    .timeLimit(.minutes(1)),
    arguments: [
        // A chat is answered.
        [
            "state": Json.string("serving"),
            "working": .array([
                .object([
                    "session": .string("a"), "step": .int(1),
                    "since": .string("2026-12-09T14:00:00Z"),
                ])
            ]),
        ],
        // A job is due in ten minutes, when the owner has been away for ten.
        [
            "state": Json.string("serving"),
            "next_jobs": .array([
                .object([
                    "job": .object([
                        "job": .string("morning"), "kept_here": .bool(false),
                        "rehearsal": .bool(false),
                    ]), "at": .string("2026-12-09T22:35:03Z"),
                ])
            ]),
        ],
    ])
func aNewVersionWaitsForWorkAndTheNextJob(_ fields: [String: Json]) async {
    let list = VersionList(.found(AppVersion(shown: "1.5", number: 15)))
    let rig = appWithANewVersion(list, MadeUp.status(with: fields))
    let keeping = Task { await rig.app.updates?.keepUpToDate() }
    await waitUntil { rig.clock.waitCount == 1 }
    rig.clock.advance(by: 600)
    await waitUntil { rig.clock.waitCount == 1 }
    #expect(await list.installed.isEmpty)
    rig.app.main.store.status = MadeUp.status("serving")
    rig.clock.advance(by: 60)
    await waitUntil { rig.clock.waitCount == 1 }
    #expect(await list.installed.count == 1)
    keeping.cancel()
}
