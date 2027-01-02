// The service inside the installed app: the steps that start and stop it ask
// macOS and run no command, it is started again when it is missing, and what
// the owner turned off or stopped stays so.

import Foundation
import Ports
import TestKit
import Testing

@testable import Core

private let app = "/Applications/Lamplighter.app"
private let front = app + "/Contents/Helpers/lamplighter"

@MainActor private final class InstalledRig {
    let clock = HandClock(startingAt: Date(timeIntervalSince1970: 1_796_854_504))
    let settings = SettingsTable()
    let tree = MadeUpTree(
        userNumber: 501, home: "/Users/made-up", temporary: "/private/tmp/made-up")
    let agent: AgentInMemory
    let commands: ScriptedCommands
    let service: InstalledService
    let steps: StepRunner

    init(_ agent: AgentInMemory = AgentInMemory()) {
        self.agent = agent
        let built = BuiltWith(code: .app(app), appVersion: "1.5")
        commands = ScriptedCommands(
            clock: clock, programs: [front: .exits(code: 0, output: okOutput, errorBytes: 0)])
        // The Applications folder is the admins', who may all write in it.
        for (path, kind, mode) in [
            ("/Applications", PathKind.folder, 0o775), (app, .folder, 0o755),
            (front, .file, 0o755),
        ] {
            tree.add(
                PathFacts(
                    path: path, kind: kind, ownerNumber: path == "/Applications" ? 0 : 501,
                    permissions: mode, accessListAllowsWriting: false))
        }
        service = InstalledService(agent: agent, settings: settings, clock: clock)
        steps = StepRunner(
            commandPath: built.commandPath, checkoutFolder: built.checkoutFolder,
            commands: commands, files: tree, log: LogList(), installed: service,
            notSetUp: { true })
    }

    /// Until the service waits before its next try.
    func untilWaiting() async {
        while clock.waitCount == 0, !Task.isCancelled { await Task.yield() }
    }

    var runs: Bool { settings.value(of: .serviceRuns) }
}

private let okOutput = Array(#"{"ok": true, "running": true}"#.utf8)

@MainActor @Test func settingUpAndStoppingAskMacOSAndRunNoCommand() async {
    let rig = InstalledRig()
    #expect(await rig.steps.run(.serviceInstall, from: .setUp) == .done([:]))
    #expect(await rig.agent.state() == .on)
    #expect(rig.runs)
    #expect(await rig.steps.run(.serviceStop, from: .main) == .done([:]))
    #expect(await rig.agent.state() == .off)
    #expect(!rig.runs)
    #expect(await rig.steps.run(.serviceStart, from: .reader) == .done([:]))
    #expect(await rig.steps.run(.serviceUninstall, from: .main) == .done([:]))
    #expect(!rig.runs)
    #expect(await rig.commands.starts.isEmpty)
}

@MainActor @Test func aStartTheOwnerAsksForGivesTheServiceToMacOSAgain() async {
    let rig = InstalledRig(AgentInMemory(.on))
    #expect(await rig.steps.run(.serviceStart, from: .reader) == .done([:]))
    #expect(await rig.agent.asked == (on: 1, off: 1))
    // What the owner turned off in System Settings is theirs to turn on.
    let turnedOff = InstalledRig(AgentInMemory(.turnedOffInSettings))
    _ = await turnedOff.steps.run(.serviceStart, from: .reader)
    #expect(await turnedOff.agent.asked == (on: 1, off: 0))
}

@MainActor @Test func otherStepsRunTheAppsOwnProgram() async {
    let rig = InstalledRig()
    #expect(rig.steps.commandProblem() == nil)
    #expect(await rig.steps.run(.serviceState, from: .main) == .done(["running": .bool(true)]))
    let command = await rig.commands.starts.first?.command
    #expect(command?.program == front)
    #expect(command?.folder == app + "/Contents/Resources/service/files")
}

@MainActor @Test func anAppWithoutItsProgramSaysSo() {
    let rig = InstalledRig()
    _ = rig.tree.removeFile(at: front)
    #expect(rig.steps.commandProblem() == .commandMissing)
}

@MainActor @Test func aStepTheSourceMayNotRunAsksMacOSNothing() async {
    let rig = InstalledRig()
    #expect(await rig.steps.run(.serviceStop, from: .reader) == .notRun(.notFromThisSource))
    #expect(await rig.agent.asked == (on: 0, off: 0))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aRefusalThatPassesIsTriedAgain() async {
    let rig = InstalledRig(AgentInMemory(refusals: 3))
    let starting = Task { await rig.steps.run(.serviceStart, from: .reader) }
    for seconds in [0.5, 1, 2] {
        await rig.untilWaiting()
        rig.clock.advance(by: seconds)
    }
    #expect(await starting.value == .done([:]))
    #expect(await rig.agent.asked.on == 4)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aStopBetweenTwoTriesCounts() async {
    let rig = InstalledRig(AgentInMemory(refusals: 1))
    let starting = Task { await rig.steps.run(.serviceStart, from: .reader) }
    await rig.untilWaiting()
    _ = await rig.steps.run(.serviceStop, from: .main)
    await rig.untilWaiting()
    rig.clock.advance(by: 0.5)
    _ = await starting.value
    #expect(await rig.agent.state() == .off)
}

@MainActor @Test(.timeLimit(.minutes(1))) func anAppBeingReplacedStartsItNoMore() async {
    let rig = InstalledRig(AgentInMemory(refusals: 1))
    let starting = Task { await rig.steps.run(.serviceStart, from: .reader) }
    await rig.untilWaiting()
    #expect(await rig.service.holdBack())
    for seconds in [0.5, 1, 2] {
        await rig.untilWaiting()
        rig.clock.advance(by: seconds)
    }
    _ = await starting.value
    #expect(await rig.agent.state() == .off)
}

@MainActor @Test func whatTheOwnerTurnedOffIsSaidUntilTheyTurnItOn() async {
    let rig = InstalledRig()
    _ = await rig.steps.run(.serviceStart, from: .reader)
    await rig.agent.ownerTurns(on: false)
    await rig.service.look()
    #expect(rig.service.isTurnedOff)
    let outcome = await rig.steps.run(.serviceStart, from: .reader)
    #expect(outcome.saying == .words(InstalledServiceWords.turnedOff))
    await rig.service.openSystemSettings()
    #expect(await rig.agent.settingsOpened == 1)
    await rig.agent.ownerTurns(on: true)
    await rig.service.look()
    #expect(!rig.service.isTurnedOff)
}

@MainActor @Test func aMissingServiceIsStartedAgainUnlessTheOwnerStoppedIt() async {
    let rig = InstalledRig()
    await rig.service.look()
    #expect(await rig.agent.asked.on == 0)
    rig.settings.set(.serviceRuns, to: true)
    await rig.service.look()
    #expect(await rig.agent.state() == .on)
    await rig.service.look()
    #expect(await rig.agent.asked.on == 1)
    _ = await rig.steps.run(.serviceStop, from: .main)
    await rig.service.look()
    #expect(await rig.agent.state() == .off)
}

@MainActor @Test func aServiceAnotherVersionStartedIsStartedByThisOne() async {
    let rig = InstalledRig(AgentInMemory(.ofAnotherVersion))
    rig.settings.set(.serviceRuns, to: true)
    await rig.service.look()
    #expect(await rig.agent.state() == .on)
    #expect(await rig.agent.asked == (on: 1, off: 1))
}

@MainActor @Test(arguments: [BackgroundServiceState.on, .ofAnotherVersion])
func aServiceMacOSKeepsIsNotCalledStopped(_ state: BackgroundServiceState) async {
    let rig = InstalledRig(AgentInMemory(state, staysOn: true))
    #expect(await !rig.service.holdBack())
    let outcome = await rig.steps.run(.serviceStop, from: .main)
    #expect(outcome.saying == .words(InstalledServiceWords.didNotStop))
}

@Test func anInstalledAppShowsTheOwnersOwnSettings() {
    let built = BuiltWith(code: .app(app), appVersion: "1.5")
    #expect(
        built.settingsFile(home: "/Users/made-up")
            == "/Users/made-up/.config/lamplighter/settings.toml")
}
