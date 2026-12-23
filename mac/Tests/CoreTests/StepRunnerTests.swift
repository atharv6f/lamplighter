// The step runner: which source may run which step, the command it builds,
// the check of the command's path before every run, the secret's way to
// standard input only, and what the log keeps of a run.

@testable import Core
import Foundation
import LinkRecords
import Ports
import TestKit
import Testing

private let home = "/Users/made-up"
private let checkout = "/Users/made-up/Lamplighter"
private let commandPath = "/Users/made-up/Lamplighter/.venv/bin/lamplighter"
private let secretNames = ["anthropic_key", "telegram_token", "made_up_secret", "phone_code"]

/// A plain entry of the made-up tree.
private func entry(
    _ path: String, _ kind: PathKind = .folder, owner: Int = 501, mode: Int = 0o755,
    accessList: Bool = false
) -> PathFacts {
    PathFacts(
        path: path, kind: kind, ownerNumber: owner, permissions: mode,
        accessListAllowsWriting: accessList)
}

/// A runner over a made-up tree whose command passes the check, and made-up
/// programs at the command's path and at `launchctl`'s.
@MainActor private final class StepRig {
    let clock = HandClock(startingAt: Date(timeIntervalSince1970: 1_796_854_504))
    let tree = MadeUpTree(userNumber: 501, home: home, temporary: "/private/tmp/made-up")
    let log = LogList()
    let commands: ScriptedCommands
    var notSetUp = false
    lazy var runner = StepRunner(
        commandPath: commandPath, checkoutFolder: checkout, commands: commands, files: tree,
        log: log, notSetUp: { [unowned self] in self.notSetUp })

    init(_ program: ScriptedProgram = .exits(code: 0, output: okOutput, errorBytes: 0)) {
        commands = ScriptedCommands(
            clock: clock, programs: [commandPath: program, "/bin/launchctl": program])
        for folder in [checkout, checkout + "/.venv", checkout + "/.venv/bin"] {
            tree.add(entry(folder))
        }
        tree.add(entry(commandPath, .file))
    }

    var starts: [ScriptedStart] {
        get async { await commands.starts }
    }
}

private let okOutput = Array(#"{"ok": true, "running": true}"#.utf8)

private let fixedEnvironment = [
    "HOME": home, "LANG": "en_US.UTF-8", "PATH": "/usr/bin:/bin:/usr/sbin:/sbin",
]

@MainActor @Test func aStepRunsTheCommandWithItsWordsInTheCheckoutAndAFixedEnvironment() async {
    let rig = StepRig(.exits(code: 0, output: okOutput, errorBytes: 17))
    let outcome = await rig.runner.run(.serviceState, from: .main)
    #expect(outcome == .done(["running": .bool(true)]))
    #expect(
        await rig.starts == [
            ScriptedStart(
                command: Command(
                    program: commandPath, arguments: ["service", "status", "--json"],
                    folder: checkout, environment: fixedEnvironment),
                input: [])
        ])
    #expect(
        rig.log.events == [
            LogEvent(
                "step_ended",
                [
                    LogField("step", .word("service_state")),
                    LogField("ending", .word("exited_0")),
                    LogField("error_bytes", .count(17)),
                ])
        ])
}

@MainActor @Test func modelStartRunsTheSystemsLaunchctlWithoutTheCommandsCheck() async {
    // launchctl writes nothing when it starts the agent.
    let rig = StepRig(.exits(code: 0, output: [], errorBytes: 0))
    // The checkout's command is gone: only `lamplighter` is checked.
    _ = rig.tree.removeFile(at: commandPath)
    let outcome = await rig.runner.run(
        .modelStart, [.launchdLabel("org.made-up.model")], from: .main)
    #expect(outcome == .done([:]))
    let start = await rig.starts.first
    #expect(start?.command.program == "/bin/launchctl")
    #expect(start?.command.arguments == ["kickstart", "gui/501/org.made-up.model"])
}

@Test func eachSourceMayRunOnlyItsOwnSteps() {
    let every = Set(Step.allCases)
    let expected: [(StepSource, Bool, Set<Step>)] = [
        (.reader, false, [.serviceStart]),
        (.reader, true, [.serviceStart]),
        (.trial, false, [.trialStop]),
        (.trial, true, [.trialStop]),
        (.main, false, every.subtracting([.trialStop, .setupSettings])),
        (.main, true, every.subtracting([.trialStop])),
        (.setUp, false, every.subtracting([.trialStop, .setupSettings, .serviceInstall])),
        (.setUp, true, every.subtracting([.trialStop])),
    ]
    for (source, notSetUp, allowed) in expected {
        let found = Set(Step.allCases.filter { $0.mayRun(from: source, notSetUp: notSetUp) })
        #expect(found == allowed, "\(source) not set up: \(notSetUp)")
    }
}

@MainActor @Test func aStepTheSourceMayNotRunStartsNothing() async {
    let rig = StepRig()
    #expect(await rig.runner.run(.serviceStop, from: .trial) == .notRun(.notFromThisSource))
    #expect(await rig.runner.run(.trialStop, from: .main) == .notRun(.notFromThisSource))
    #expect(await rig.starts.isEmpty)
}

@MainActor @Test func theWatchersStateIsAskedAtThePress() async {
    let rig = StepRig()
    let arguments: [StepArgument] = [.choice("paid_only"), .zone("Europe/London")]
    #expect(
        await rig.runner.run(.setupSettings, arguments, from: .setUp)
            == .notRun(.notFromThisSource))
    rig.notSetUp = true
    #expect(
        await rig.runner.run(.setupSettings, arguments, from: .setUp)
            == .done(["running": .bool(true)]))
    #expect(await rig.starts.count == 1)
}

@MainActor @Test func aLongStepIsNotRunAsAShortOne() async {
    let rig = StepRig()
    #expect(await rig.runner.run(.serviceUpdate, from: .main) == .notRun(.otherForm))
    #expect(await rig.starts.isEmpty)
}

@MainActor @Test func anArgumentThatDoesNotFitStartsNothing() async {
    let rig = StepRig()
    let outcome = await rig.runner.run(
        .secretRemove, [.name("not_a_secret", from: secretNames)], from: .main)
    #expect(outcome == .notRun(.argumentDoesNotFit))
    #expect(await rig.runner.run(.secretRemove, [], from: .main) == .notRun(.argumentDoesNotFit))
    #expect(await rig.starts.isEmpty)
}

@MainActor @Test func aSecretGoesToStandardInputOnlyAndTheHolderIsCleared() async {
    let rig = StepRig()
    let marker = "made-up-secret-marker"
    let holder = SecretHolder(Array(marker.utf8))
    let outcome = await rig.runner.run(
        .secretPut, [.name("made_up_secret", from: secretNames)], secret: holder, from: .main)
    #expect(outcome == .done(["running": .bool(true)]))
    #expect(holder.isEmpty)
    let start = await rig.starts.first
    #expect(start?.input == Array(marker.utf8))
    let seen =
        (start?.command.arguments ?? []) + (start?.command.environment.values.map(\.self) ?? [])
    #expect(!seen.contains { $0.contains("marker") })
    #expect(!"\(rig.log.events)".contains("marker"))
}

@MainActor @Test func aSecretMustGoWithTheOneStepThatTakesOne() async {
    let rig = StepRig()
    let name: [StepArgument] = [.name("made_up_secret", from: secretNames)]
    #expect(await rig.runner.run(.secretPut, name, from: .main) == .notRun(.secretDoesNotFit))
    let holder = SecretHolder(Array("made up".utf8))
    #expect(
        await rig.runner.run(.secretRemove, name, secret: holder, from: .main)
            == .notRun(.secretDoesNotFit))
    // The press clears the field also when nothing ran.
    #expect(holder.isEmpty)
    // Nothing typed is no secret.
    #expect(
        await rig.runner.run(.secretPut, name, secret: SecretHolder([]), from: .main)
            == .notRun(.secretDoesNotFit))
    #expect(await rig.starts.isEmpty)
}

@MainActor @Test func anAccountAtAnAddressMayHaveNoKey() async {
    let rig = StepRig()
    let address: [StepArgument] = [.address("http://localhost:8080/v1")]
    let without = SecretHolder([])
    #expect(
        await rig.runner.run(.secretPutAt, address, secret: without, from: .main)
            == .done(["running": .bool(true)]))
    let with = SecretHolder(Array("made up".utf8))
    _ = await rig.runner.run(.secretPutAt, address, secret: with, from: .main)
    #expect(with.isEmpty)
    #expect(await rig.starts.map(\.input) == [[], Array("made up".utf8)])
}

@MainActor @Test func theRunnerWaitsTheStepsTimeLimitAndNoLonger() async {
    let rig = StepRig(.hangs)
    async let outcome = rig.runner.run(.serviceStop, from: .main)
    // A time limit cancels the test, and a loop that never asks would hold
    // it for ever.
    while rig.clock.waitCount == 0, !Task.isCancelled {
        await Task.yield()
    }
    rig.clock.advance(by: 29)
    #expect(rig.clock.waitCount == 1)
    rig.clock.advance(by: 1)
    #expect(rig.clock.waitCount == 0)
    // Ends a wait that is too long, so a broken runner fails the test rather
    // than holds it.
    rig.clock.advance(by: 3600)
    #expect(
        await outcome
            == .failed(StepFailure(reason: "took_too_long", message: nil, ending: .tookTooLong)))
}

@MainActor @Test func outputUpToTheCapIsReadAndMoreIsBadOutput() async {
    let object = Array(#"{"ok": true}"#.utf8)
    let atCap = object + Array(repeating: UInt8(ascii: " "), count: 1_048_576 - object.count)
    let full = StepRig(.exits(code: 0, output: atCap, errorBytes: 0))
    #expect(await full.runner.run(.serviceStart, from: .main) == .done([:]))
    let over = StepRig(.exits(code: 0, output: atCap + [UInt8(ascii: " ")], errorBytes: 0))
    #expect(
        await over.runner.run(.serviceStart, from: .main)
            == .failed(StepFailure(reason: "bad_output", message: nil, ending: .exited(code: 0))))
}

@MainActor @Test func aProgramThatCannotStartIsNotRun() async {
    let rig = StepRig()
    // This made-up runner has no programs at all.
    let bare = StepRunner(
        commandPath: commandPath, checkoutFolder: checkout,
        commands: ScriptedCommands(clock: rig.clock, programs: [:]), files: rig.tree,
        log: rig.log, notSetUp: { false })
    #expect(await bare.run(.serviceStart, from: .main) == .notRun(.couldNotStart))
}

/// A disk whose user's record cannot be read.
private struct NoHomeRecord: FileFacts {
    let tree: MadeUpTree
    func facts(of path: String) -> [PathFacts] { tree.facts(of: path) }
    func temporaryFolder() -> String { tree.temporaryFolder() }
    func homeFolder() -> String? { nil }
    func makeOwnerOnlyFolder(at path: String) -> FolderMaking { tree.makeOwnerOnlyFolder(at: path) }
    func removeFile(at path: String) -> FileRemoval { tree.removeFile(at: path) }
    func userNumber() -> Int { tree.userNumber() }
}

@MainActor @Test func withNoHomeFolderNothingRuns() async {
    let rig = StepRig()
    let runner = StepRunner(
        commandPath: commandPath, checkoutFolder: checkout, commands: rig.commands,
        files: NoHomeRecord(tree: rig.tree), log: rig.log, notSetUp: { false })
    #expect(await runner.run(.serviceStart, from: .main) == .notRun(.noHomeFolder))
    #expect(await rig.starts.isEmpty)
}

@MainActor @Test func launchctlThatEndsBadlyIsAFailedStepWithItsEnding() async {
    // launchctl's own words on standard error are never read.
    let rig = StepRig(.exits(code: 113, output: [], errorBytes: 40))
    let outcome = await rig.runner.run(
        .modelStart, [.launchdLabel("org.made-up.model")], from: .main)
    #expect(
        outcome
            == .failed(
                StepFailure(reason: "program_failed", message: nil, ending: .exited(code: 113))))
    #expect(outcome.saying == .words("It ended with exit code 113."))
}

@MainActor @Test func startItAgainRunsTheModelServersAgent() async {
    let rig = StepRig(.exits(code: 0, output: [], errorBytes: 0))
    let restart = ModelRestart()
    await restart.press(steps: rig.runner, from: .main)
    let arguments = await rig.starts.first?.command.arguments
    #expect(arguments == ["kickstart", "gui/501/local.lamplighter.model"])
    #expect(restart.failed == nil)
    #expect(!restart.starting)
}

@MainActor @Test func startItAgainSaysWhyItDidNotStartTheModel() async {
    let rig = StepRig(.exits(code: 113, output: [], errorBytes: 0))
    let restart = ModelRestart()
    await restart.press(steps: rig.runner, from: .main)
    #expect(restart.failed == .words("It ended with exit code 113."))
    await ModelRestart().press(steps: nil, from: .main)
    #expect(await rig.starts.count == 1)
}
