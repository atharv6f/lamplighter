// Getting Lamplighter press by press: the trail of five words over six
// screens, the service installed only while not set up, the first settings
// written with this Mac's zone and the route the owner's choices give, and
// nothing installed or written on a service that has run. The paths are made
// up.

import Foundation
import LinkRecords
import Ports
import TestKit
import Testing
import Words

@testable import Core

private let home = "/Users/made-up"
private let checkout = "/Users/made-up/Lamplighter"
private let commandPath = "/Users/made-up/Lamplighter/.venv/bin/lamplighter"

private let okOutput = Array(#"{"ok": true}"#.utf8)
private let failedOutput = Array(
    #"{"ok": false, "reason": "made_up_reason", "message": "made-up words"}"#.utf8)

/// A set-up over a made-up tree whose command passes the check, with one
/// made-up program that answers every step the same way.
@MainActor private final class SetUpRig {
    let clock = HandClock(
        startingAt: Date(timeIntervalSince1970: 1_796_854_504), zone: "Europe/London")
    let tree = MadeUpTree(userNumber: 501, home: home, temporary: "/private/tmp/made-up")
    let commands: ScriptedCommands
    let navigation = Navigation(top: .setUp(.welcome))
    var notSetUp = true
    /// What the flow is told at each of its asks, first to last, when set;
    /// the runner is told `notSetUp`.
    var flowAsks: [Bool]?
    /// The main source's link, for the acts sent on a service that has run.
    let acts = ActRig(capabilities: ["link", "sessions", "settings", "models"])
    lazy var flow = SetUpFlow(
        steps: StepRunner(
            commandPath: commandPath, checkoutFolder: checkout, commands: commands, files: tree,
            log: LogList(), notSetUp: { [unowned self] in self.notSetUp }),
        acts: acts.runner, loader: acts.link.loader, navigation: navigation,
        notSetUp: { [unowned self] in self.flowSays() }, clock: clock,
        setUpDone: { [unowned self] in self.setUpDoneCount += 1 })
    /// How many times the flow told the watcher the set-up is done.
    var setUpDoneCount = 0

    private func flowSays() -> Bool {
        guard var asks = flowAsks, !asks.isEmpty else { return notSetUp }
        let answer = asks.removeFirst()
        flowAsks = asks
        return answer
    }

    init(answering output: [UInt8] = okOutput) {
        commands = ScriptedCommands(
            clock: clock,
            programs: [commandPath: .exits(code: 0, output: output, errorBytes: 0)])
        for folder in [checkout, checkout + "/.venv", checkout + "/.venv/bin"] {
            tree.add(
                PathFacts(
                    path: folder, kind: .folder, ownerNumber: 501, permissions: 0o755,
                    accessListAllowsWriting: false))
        }
        tree.add(
            PathFacts(
                path: commandPath, kind: .file, ownerNumber: 501, permissions: 0o755,
                accessListAllowsWriting: false))
    }

    /// The words of each command run, in order.
    var ran: [[String]] {
        get async { await commands.starts.map(\.command.arguments) }
    }
}

private let install = ["service", "install", "--json"]

@Test func theTrailHasFiveWordsOverSixScreens() {
    #expect(SetUpTrail.words == ["Welcome", "Running", "The model", "Updates", "Set-up"])
    #expect(SetUpPage.allCases.map(SetUpTrail.at) == [0, 1, 2, 3, 4, 4])
}

@MainActor @Test func eachPressWithNoStepGoesOnToTheNextScreen() async {
    let rig = SetUpRig()
    rig.flow.welcomed()
    #expect(rig.navigation.current == .setUp(.service))
    rig.flow.noModelNow()
    #expect(rig.navigation.current == .setUp(.updates))
    rig.flow.updatesChosen()
    #expect(rig.navigation.current == .setUp(.firstRun))
    // This copy was built on this Mac: the updates write nothing.
    #expect(await rig.ran.isEmpty)
}

@MainActor @Test func whileNotSetUpTheSetUpCannotBeLeft() {
    let rig = SetUpRig()
    rig.flow.welcomed()
    #expect(!rig.flow.canLeave)
    rig.flow.leave()
    #expect(rig.navigation.current == .setUp(.service))
}

@MainActor @Test func setUpAgainLeavesForTheGeneralSettings() {
    let rig = SetUpRig()
    rig.notSetUp = false
    rig.navigation.openTop(.settings(.general))
    rig.navigation.openTop(.setUp(.welcome))
    rig.flow.welcomed()
    #expect(rig.flow.canLeave)
    rig.flow.leave()
    #expect(rig.navigation.current == .settings(.general))
}

@MainActor @Test(.timeLimit(.minutes(1))) func whileNotSetUpLettingItRunInstallsTheService() async {
    let rig = SetUpRig()
    await rig.flow.letItRun()
    #expect(await rig.ran == [install])
    #expect(rig.flow.installed)
    #expect(rig.navigation.current == .setUp(.model))
}

@MainActor @Test(.timeLimit(.minutes(1))) func anInstallThatFailsStaysAndSaysSo() async {
    let rig = SetUpRig(answering: failedOutput)
    await rig.flow.letItRun()
    #expect(!rig.flow.installed)
    #expect(rig.navigation.current == .setUp(.welcome))
    guard case .failed(let failure) = rig.flow.failure else {
        Issue.record("The failure was not kept")
        return
    }
    #expect(failure.reason == "made_up_reason")
    #expect(!rig.flow.working)
}

@MainActor @Test(.timeLimit(.minutes(1))) func onAServiceThatHasRunNothingIsInstalledOrWritten()
    async
{
    let rig = SetUpRig()
    rig.notSetUp = false
    await rig.flow.letItRun()
    // The row says it is done, and the press goes on.
    #expect(rig.navigation.current == .setUp(.model))
    #expect(rig.flow.failure == nil)
    let farEnd = await rig.acts.link.connect()
    await shows(settings(zone: "Europe/London"), on: farEnd, rig: rig)
    await rig.flow.startFirstChat()
    #expect(await rig.ran.isEmpty)
    #expect(await rig.acts.link.nextIsOnlyARead(farEnd))
    #expect(rig.setUpDoneCount == 0)
    #expect(rig.navigation.current == .home)
}

@MainActor @Test(.timeLimit(.minutes(1))) func onAServiceThatHasRunAnotherZoneIsSentAsAnAct()
    async
{
    let rig = SetUpRig()
    rig.notSetUp = false
    rig.navigation.openTop(.setUp(.firstRun))
    let farEnd = await rig.acts.link.connect()
    await shows(settings(zone: "Asia/Kolkata", rev: "made-up-settings"), on: farEnd, rig: rig)
    async let started: Void = rig.flow.startFirstChat()
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("settings.set"))
    #expect(params(line)["zone"] == .string("Europe/London"))
    #expect(params(line)["rev"] == .string("made-up-settings"))
    // Only the zone is sent: every other setting stays as the owner set it.
    #expect(params(line)["default_mode"] == nil || params(line)["default_mode"] == .null)
    #expect(rig.navigation.current == .setUp(.firstRun))
    await farEnd.write(resultLine(callNumber(line), zoneSet(settings(zone: "Europe/London"))))
    await started
    #expect(await rig.ran.isEmpty)
    #expect(rig.navigation.current == .home)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aZoneTheServiceRefusedStaysOnTheFirstRun() async {
    let rig = SetUpRig()
    rig.notSetUp = false
    rig.navigation.openTop(.setUp(.firstRun))
    let farEnd = await rig.acts.link.connect()
    await shows(settings(zone: "Asia/Kolkata"), on: farEnd, rig: rig)
    async let started: Void = rig.flow.startFirstChat()
    let line = await sentCall(farEnd)
    await farEnd.write(
        refusalLine(callNumber(line), madeUpRefusal("changed_since_shown", kind: .conflict)))
    await started
    #expect(rig.navigation.current == .setUp(.firstRun))
}

@MainActor @Test(.timeLimit(.minutes(1))) func beforeTheSettingsAreReadTheFirstChatWaits() async {
    let rig = SetUpRig()
    rig.notSetUp = false
    rig.navigation.openTop(.setUp(.firstRun))
    let farEnd = await rig.acts.link.connect()
    await rig.flow.startFirstChat()
    #expect(await rig.acts.link.nextIsOnlyARead(farEnd))
    #expect(rig.navigation.current == .setUp(.firstRun))
}

@MainActor @Test(.timeLimit(.minutes(1))) func onAServiceThatHasRunFirstModelsSendsModelChoose()
    async
{
    let rig = SetUpRig()
    rig.notSetUp = false
    rig.navigation.openTop(.setUp(.models))
    let farEnd = await rig.acts.link.connect()
    await shows(models(choice: "this_mac_only", rev: "made-up-models"), on: farEnd, rig: rig)
    // The choice starts at the service's own.
    rig.flow.takeShownChoice()
    #expect(rig.flow.chosenRoute == .thisMacOnly)
    rig.flow.chosenRoute = .paidOnly
    async let chosen: Void = rig.flow.modelsChosen()
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("model.choose"))
    #expect(params(line)["choice"] == .string("paid_only"))
    #expect(params(line)["rev"] == .string("made-up-models"))
    await farEnd.write(resultLine(callNumber(line), ModelChooseReturns(atPos: 9)))
    await chosen
    #expect(await rig.ran.isEmpty)
    #expect(rig.navigation.current == .setUp(.firstRun))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aChallengedChoiceGoesOnOnlyOnceConfirmed() async {
    let rig = SetUpRig()
    rig.notSetUp = false
    rig.navigation.openTop(.setUp(.models))
    let farEnd = await rig.acts.link.connect()
    await shows(models(choice: "this_mac_only", rev: "made-up-models"), on: farEnd, rig: rig)
    rig.flow.chosenRoute = .thisMacFirst
    let challenge = madeUpChallenge(.press)
    async let chosen: Void = rig.flow.modelsChosen()
    let first = await sentCall(farEnd)
    await farEnd.write(
        refusalLine(
            callNumber(first),
            madeUpRefusal("confirmation_needed", kind: .needsUser, challenge: challenge)))
    await chosen
    #expect(rig.flow.choose.state == .confirming(challenge))
    #expect(rig.navigation.current == .setUp(.models))
    guard let card = rig.flow.choose.card else {
        Issue.record("No card for the challenge")
        return
    }
    await rig.acts.arm(card)
    async let confirmed: Void = rig.flow.confirmChoice()
    let second = await sentCall(farEnd)
    #expect(params(second)["confirm"] == .object(["challenge": .string("made-up-challenge")]))
    await farEnd.write(resultLine(callNumber(second), ModelChooseReturns(atPos: 9)))
    await confirmed
    #expect(rig.navigation.current == .setUp(.firstRun))
}

@MainActor @Test(.timeLimit(.minutes(1))) func anUnchangedChoiceSendsNothingAndGoesOn() async {
    let rig = SetUpRig()
    rig.notSetUp = false
    rig.navigation.openTop(.setUp(.models))
    let farEnd = await rig.acts.link.connect()
    await shows(models(choice: "paid_only", rev: "made-up-models"), on: farEnd, rig: rig)
    rig.flow.takeShownChoice()
    await rig.flow.modelsChosen()
    #expect(await rig.acts.link.nextIsOnlyARead(farEnd))
    #expect(rig.navigation.current == .setUp(.firstRun))
}

@MainActor @Test(.timeLimit(.minutes(1))) func withNoKeyTheFirstSettingsUseOnlyTheModelOnThisMac()
    async
{
    let rig = SetUpRig()
    await rig.flow.startFirstChat()
    #expect(
        await rig.ran == [
            ["setup", "write", "--route", "this_mac_only", "--zone", "Europe/London"], install,
        ])
    // The watcher looks for the service again once, and the home screen shows
    // it connecting.
    #expect(rig.setUpDoneCount == 1)
    #expect(rig.navigation.current == .home)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aServiceThatDidNotStayUpIsInstalledAfterTheSettings()
    async
{
    // Installed with no settings yet, the service did not stay up, so the
    // watcher still says "Not set up": with the settings written, it is
    // installed again.
    let rig = SetUpRig()
    await rig.flow.letItRun()
    await rig.flow.startFirstChat()
    #expect(await rig.ran.filter { $0 == install }.count == 2)
}

@MainActor @Test(.timeLimit(.minutes(1)))
func aProcessRunningOnceTheSettingsAreWrittenIsNotInstalled()
    async
{
    let rig = SetUpRig()
    // Not set up at the press; a process runs once the settings are written.
    rig.flowAsks = [true, false]
    await rig.flow.startFirstChat()
    #expect(await rig.ran.map(\.first) == ["setup"])
    #expect(rig.navigation.current == .home)
}

@MainActor @Test(.timeLimit(.minutes(1))) func failedFirstSettingsInstallNothingAndStay() async {
    let rig = SetUpRig(answering: failedOutput)
    rig.navigation.openTop(.setUp(.firstRun))
    await rig.flow.startFirstChat()
    #expect(await rig.ran.count == 1)
    #expect(rig.setUpDoneCount == 0)
    #expect(rig.navigation.current == .setUp(.firstRun))
}

@MainActor @Test(.timeLimit(.minutes(1))) func settingsAlreadyThereAreKeptAndTheServiceInstalled()
    async
{
    // An earlier press wrote the settings and its install did not end well:
    // the step refuses to write over them, and the set-up goes on.
    let rig = SetUpRig(answering: Array(#"{"ok": false, "reason": "already_set_up"}"#.utf8))
    rig.navigation.openTop(.setUp(.firstRun))
    await rig.flow.startFirstChat()
    #expect(await rig.ran.map(\.first) == ["setup", "service"])
}

@MainActor @Test func theRouteWrittenFollowsTheKeyTheModelAndTheChoice() {
    let rig = SetUpRig()
    #expect(rig.flow.routeToWrite == .thisMacOnly)
    rig.flow.savedAKey()
    // A key and no model on this Mac: only the paid one, and no choice shown.
    #expect(rig.flow.routeToWrite == .paidOnly)
    #expect(rig.navigation.current == .setUp(.firstRun))
    rig.flow.modelDownloaded()
    #expect(rig.flow.routeToWrite == .thisMacFirst)
    rig.flow.chosenRoute = .thisMacOnly
    #expect(rig.flow.routeToWrite == .thisMacOnly)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aKeySavedWithAModelHereAsksWhichDoesTheWork()
    async
{
    let rig = SetUpRig()
    rig.flow.modelDownloaded()
    #expect(rig.navigation.current == .setUp(.updates))
    rig.flow.savedAKey()
    #expect(rig.navigation.current == .setUp(.models))
    // While not set up the choice is held for the first settings.
    await rig.flow.modelsChosen()
    #expect(rig.flow.choose.state == .ready)
    #expect(rig.navigation.current == .setUp(.firstRun))
}

/// The service's answer to a read, held as an open screen holds it.
@MainActor private func shows<Params: Codable & Sendable, Returns: Codable & Sendable>(
    _ read: (Call<Params, Returns>, Params, Returns), on farEnd: PipeFarEnd, rig: SetUpRig
) async {
    async let opened: Void = rig.acts.link.loader.open(read.0, read.1)
    let line = await sentCall(farEnd)
    await farEnd.write(resultLine(callNumber(line), read.2))
    await opened
}

private func decoded<Record: Decodable>(_ json: String) -> Record {
    do {
        return try JSONDecoder().decode(Record.self, from: Data(json.utf8))
    } catch {
        preconditionFailure("A made-up answer did not decode: \(error)")
    }
}

private func ownerSettings(zone: String) -> String {
    """
    {"zone": "\(zone)", "default_mode": "ask", "notices_to_phone": false, "trace_port": null,
     "trace_viewer_up": false, "day_follows_zone": true}
    """
}

private func settings(zone: String, rev: String = "made-up-settings")
    -> (Call<SettingsGetParams, SettingsGetReturns>, SettingsGetParams, SettingsGetReturns)
{
    let answer: SettingsGetReturns = decoded(
        #"{"settings": \#(ownerSettings(zone: zone)), "rev": "\#(rev)", "at_pos": 7}"#)
    return (Calls.settingsGet, SettingsGetParams(), answer)
}

private func zoneSet(
    _ read: (Call<SettingsGetParams, SettingsGetReturns>, SettingsGetParams, SettingsGetReturns)
) -> SettingsSetReturns {
    SettingsSetReturns(settings: read.2.settings, atPos: 8)
}

private func models(choice: String, rev: String)
    -> (Call<ModelListParams, ModelListReturns>, ModelListParams, ModelListReturns)
{
    let answer: ModelListReturns = decoded(
        #"{"models": [], "choice": "\#(choice)", "routes": {}, "moved_up": 0, "rev": "\#(rev)", "at_pos": 7}"#
    )
    return (Calls.modelList, ModelListParams(), answer)
}

private func params(_ line: [String: Json]) -> [String: Json] {
    guard case .object(let params) = line["params"] else { return [:] }
    return params
}

@Test func theSetUpOpensBeforeTheServiceOffersAnything() {
    let lines = RouteLines(routes: SetUpRoutes.lines, parts: SetUpRoutes.parts)
    let everyRoute = Set(RouteName.allCases)
    #expect(gate(.setUp, lines: lines, offered: [], built: everyRoute) == .opens(parts: []))
}

@Test func theDownloadSaysItsSizeInWholeGigabytes() {
    #expect(
        SetUpWords.downloadSize(bytes: 21_400_000_000)
            == "About 21 GB. It is checked against its hash before it is ever started.")
    #expect(
        SetUpWords.downloadSize(bytes: 300_000_000)
            == "Under 1 GB. It is checked against its hash before it is ever started.")
}
