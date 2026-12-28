// The welcome's one press: the first settings with this Mac's zone and all
// work kept on this Mac, then the service, and a page that stays and says so
// when either did not end well. The paths are made up.

import Foundation
import Ports
import TestKit
import Testing

@testable import Core

private let home = "/Users/made-up"
private let checkout = "/Users/made-up/Lamplighter"
private let commandPath = "/Users/made-up/Lamplighter/.venv/bin/lamplighter"

private let okOutput = Array(#"{"ok": true}"#.utf8)
private let failedOutput = Array(
    #"{"ok": false, "reason": "made_up_reason", "message": "made-up words"}"#.utf8)

/// A set-up over a made-up tree whose command passes the check, with one
/// made-up program that does the same at every step.
@MainActor private final class SetUpRig {
    let clock = HandClock(
        startingAt: Date(timeIntervalSince1970: 1_796_854_504), zone: "Europe/London")
    let tree = MadeUpTree(userNumber: 501, home: home, temporary: "/private/tmp/made-up")
    let commands: ScriptedCommands
    let navigation = Navigation(top: .setUp(.welcome))
    let switches = AppSwitches(settings: SettingsTable())
    var notSetUp = true
    /// How many times the flow told the watcher the set-up is done.
    var setUpDoneCount = 0
    lazy var flow = SetUpFlow(
        steps: StepRunner(
            commandPath: commandPath, checkoutFolder: checkout, commands: commands, files: tree,
            log: LogList(), notSetUp: { [unowned self] in self.notSetUp }),
        way: SetUpWay(navigation: navigation, switches: switches),
        touch: .asksNothing(.finger), clock: clock,
        setUpDone: { [unowned self] in self.setUpDoneCount += 1 })

    convenience init(answering output: [UInt8] = okOutput) {
        self.init(running: .exits(code: 0, output: output, errorBytes: 0))
    }

    init(running program: ScriptedProgram) {
        commands = ScriptedCommands(clock: clock, programs: [commandPath: program])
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

private let write = ["setup", "write", "--route", "this_mac_only", "--zone", "Europe/London"]
private let install = ["service", "install", "--json"]

@MainActor @Test(.timeLimit(.minutes(1)))
func theOnePressWritesTheFirstSettingsThenInstallsTheService() async {
    let rig = SetUpRig()
    await rig.flow.getStarted()
    // Nothing leaves this Mac until the owner picks a model.
    #expect(await rig.ran == [write, install])
    #expect(rig.setUpDoneCount == 1)
    #expect(rig.navigation.current == .setUp(.checkMac))
    // Closed now, the set-up goes on from here at the next start.
    #expect(rig.switches.value(of: .settingUp))
    #expect(rig.flow.failure == nil)
    #expect(!rig.flow.working)
}

@MainActor @Test(.timeLimit(.minutes(1))) func firstSettingsThatFailInstallNothingAndSaySo() async {
    let rig = SetUpRig(answering: failedOutput)
    await rig.flow.getStarted()
    #expect(await rig.ran == [write])
    #expect(rig.setUpDoneCount == 0)
    #expect(rig.navigation.current == .setUp(.welcome))
    #expect(!rig.switches.value(of: .settingUp))
    guard case .failed(let failure) = rig.flow.failure else {
        Issue.record("The failure was not kept")
        return
    }
    #expect(failure.reason == "made_up_reason")
    #expect(!rig.flow.working)
}

@MainActor @Test(.timeLimit(.minutes(1))) func settingsAlreadyThereStandAndTheInstallIsTried()
    async
{
    // An earlier press wrote the settings and its install did not end well.
    // The one made-up program gives both steps this answer, so here the
    // install fails too, and the page stays.
    let rig = SetUpRig(answering: Array(#"{"ok": false, "reason": "already_set_up"}"#.utf8))
    await rig.flow.getStarted()
    #expect(await rig.ran == [write, install])
    #expect(rig.setUpDoneCount == 0)
    #expect(rig.navigation.current == .setUp(.welcome))
    #expect(rig.flow.failure != nil)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aSecondPressWhileItWorksRunsNothing() async {
    // The first step ends only once the clock moves, so the first press is
    // still at work at the second, however slow the machine is.
    let rig = SetUpRig(running: .hangs)
    async let first: Void = rig.flow.getStarted()
    while rig.clock.waitCount == 0, !Task.isCancelled { await Task.yield() }
    #expect(rig.flow.working)
    await rig.flow.getStarted()
    #expect(await rig.ran == [write])
    rig.clock.advance(by: 3600)
    await first
    #expect(!rig.flow.working)
}
