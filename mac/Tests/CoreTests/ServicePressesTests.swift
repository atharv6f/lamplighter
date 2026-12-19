// "Restart" and "Stop" at the foot of the status page: each runs its own
// step, one at a time, and says why when the step did not do its work. The
// paths are made up.

import Foundation
import LinkRecords
import Ports
import TestKit
import Testing

@testable import Core

private let home = "/Users/made-up"
private let checkout = "/Users/made-up/Lamplighter"
private let commandPath = "/Users/made-up/Lamplighter/.venv/bin/lamplighter"

/// A runner over a made-up tree whose command passes the check, with one
/// made-up program that answers every step the same way.
@MainActor private final class PressRig {
    let clock = HandClock(startingAt: Date(timeIntervalSince1970: 1_796_854_504))
    let tree = MadeUpTree(userNumber: 501, home: home, temporary: "/private/tmp/made-up")
    let commands: ScriptedCommands
    lazy var runner = StepRunner(
        commandPath: commandPath, checkoutFolder: checkout, commands: commands, files: tree,
        log: LogList(), notSetUp: { false })
    let presses = ServicePresses()

    init(_ program: ScriptedProgram) {
        commands = ScriptedCommands(clock: clock, programs: [commandPath: program])
        for path in [checkout, checkout + "/.venv", checkout + "/.venv/bin", commandPath] {
            tree.add(
                PathFacts(
                    path: path, kind: path == commandPath ? .file : .folder, ownerNumber: 501,
                    permissions: 0o755, accessListAllowsWriting: false))
        }
    }

    /// The words of each command run, in order.
    var ran: [[String]] {
        get async { await commands.starts.map(\.command.arguments) }
    }
}

private let okOutput = Array(#"{"ok": true}"#.utf8)

@MainActor @Test func restartRunsTheServicesRestartAndStopItsStop() async {
    let rig = PressRig(.exits(code: 0, output: okOutput, errorBytes: 0))
    await rig.presses.press(.restart, steps: rig.runner, from: .main)
    await rig.presses.press(.stop, steps: rig.runner, from: .main)
    #expect(await rig.ran == [["service", "restart", "--json"], ["service", "stop", "--json"]])
    #expect(rig.presses.failed == nil)
    #expect(rig.presses.running == nil)
}

@MainActor @Test func aPressThatDidNotWorkSaysWhichAndWhy() async {
    let failed = Array(
        #"{"ok": false, "reason": "made_up_reason", "message": "made-up words"}"#.utf8)
    let rig = PressRig(.exits(code: 1, output: failed, errorBytes: 0))
    await rig.presses.press(.stop, steps: rig.runner, from: .main)
    #expect(
        rig.presses.failed
            == ServicePressFailure(press: .stop, saying: .message(RecordText("made-up words"))))
}

@MainActor @Test func aPressThatWorksClearsTheLastFailure() async {
    let failing = PressRig(.exits(code: 113, output: [], errorBytes: 0))
    let working = PressRig(.exits(code: 0, output: okOutput, errorBytes: 0))
    let presses = ServicePresses()
    await presses.press(.restart, steps: failing.runner, from: .main)
    #expect(presses.failed?.press == .restart)
    await presses.press(.restart, steps: working.runner, from: .main)
    #expect(presses.failed == nil)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aPressWhileOneRunsDoesNothing() async {
    let rig = PressRig(.hangs)
    let first = Task { await rig.presses.press(.restart, steps: rig.runner, from: .main) }
    while await rig.commands.starts.isEmpty { await Task.yield() }
    #expect(rig.presses.running == .restart)
    await rig.presses.press(.stop, steps: rig.runner, from: .main)
    #expect(await rig.ran == [["service", "restart", "--json"]])
    rig.clock.advance(by: 31)
    await first.value
    #expect(rig.presses.running == nil)
    #expect(rig.presses.failed?.press == .restart)
}

@MainActor @Test func withNoRunnerNothingRuns() async {
    let presses = ServicePresses()
    await presses.press(.stop, steps: nil, from: .main)
    #expect(presses.running == nil)
    #expect(presses.failed == nil)
}

@MainActor @Test func theTrialsShellRunsNeitherStep() async {
    let rig = PressRig(.exits(code: 0, output: okOutput, errorBytes: 0))
    await rig.presses.press(.stop, steps: rig.runner, from: .trial)
    #expect(await rig.ran.isEmpty)
    #expect(rig.presses.failed?.press == .stop)
}

@Test func onlyTheMainSourcesPageDrawsThePresses() {
    for press in [ServicePress.restart, .stop] {
        #expect(press.isDrawn(from: .main))
        #expect(!press.isDrawn(from: .reader))
        #expect(!press.isDrawn(from: .trial))
    }
}

@MainActor @Test(.timeLimit(.minutes(1))) func aNewPressHidesTheLastFailureWhileItRuns() async {
    let failing = PressRig(.exits(code: 113, output: [], errorBytes: 0))
    let hanging = PressRig(.hangs)
    let presses = ServicePresses()
    await presses.press(.stop, steps: failing.runner, from: .main)
    let second = Task { await presses.press(.restart, steps: hanging.runner, from: .main) }
    while await hanging.commands.starts.isEmpty { await Task.yield() }
    #expect(presses.failed == nil)
    hanging.clock.advance(by: 31)
    await second.value
}
