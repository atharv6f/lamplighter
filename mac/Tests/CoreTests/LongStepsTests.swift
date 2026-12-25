// Steps that run long: each line read as one JSON object, the line cap, the
// time limit from the table, stopping, closing the input, and the log.

@testable import Core
import Foundation
import LinkRecords
import Ports
import TestKit
import Testing

private let home = "/Users/made-up"
private let checkout = "/Users/made-up/Lamplighter"
private let commandPath = "/Users/made-up/Lamplighter/bin/lamplighter"

/// A runner whose command passes the check, with one made-up program at its
/// path.
@MainActor private final class LongRig {
    let clock = HandClock(startingAt: Date(timeIntervalSince1970: 1_796_854_504))
    let log = LogList()
    let tree: MadeUpTree
    let commands: ScriptedCommands
    let runner: StepRunner

    init(_ program: ScriptedProgram) {
        let tree = MadeUpTree(userNumber: 501, home: home, temporary: "/private/tmp/made-up")
        self.tree = tree
        for folder in [checkout, checkout + "/bin"] {
            tree.add(
                PathFacts(
                    path: folder, kind: .folder, ownerNumber: 501, permissions: 0o755,
                    accessListAllowsWriting: false))
        }
        tree.add(
            PathFacts(
                path: commandPath, kind: .file, ownerNumber: 501, permissions: 0o755,
                accessListAllowsWriting: false))
        commands = ScriptedCommands(clock: clock, programs: [commandPath: program])
        runner = StepRunner(
            commandPath: commandPath, checkoutFolder: checkout, commands: commands, files: tree,
            log: log, notSetUp: { false })
    }

    /// Starts the step, or records an issue and gives nil.
    func start(
        _ step: Step, _ arguments: [StepArgument] = [], secret: SecretHolder? = nil
    ) async -> LongStep? {
        guard
            case .running(let running) = await runner.start(
                step, arguments, secret: secret, from: .main)
        else {
            Issue.record("\(step) did not start")
            return nil
        }
        return running
    }
}

private let fetch: [StepArgument] = [.name("made-up-model", from: ["made-up-model"])]

@MainActor @Test(.timeLimit(.minutes(1))) func eachLineIsReadAsOneObjectUntilTheEnd() async {
    let output = Array("{\"done_bytes\": 10}\nnot json\n[]\n{\"ok\": true}\n".utf8)
    let rig = LongRig(.exits(code: 0, output: output, errorBytes: 5))
    guard let step = await rig.start(.modelDownload, fetch) else { return }
    #expect(await step.next() == .line(["done_bytes": .int(10)]))
    #expect(await step.next() == .badLine)
    #expect(await step.next() == .badLine)
    #expect(await step.next() == .line(["ok": .bool(true)]))
    #expect(await step.next() == .ended(.exited(code: 0)))
    #expect(await step.next() == .ended(.exited(code: 0)))
    let start = await rig.commands.starts.first
    #expect(start?.command.arguments == ["models", "fetch", "made-up-model"])
    #expect(start?.input == [])
    // The end is logged once, with the count of error bytes only.
    #expect(
        rig.log.events == [
            LogEvent(
                "step_ended",
                [
                    LogField("step", .word("model_download")),
                    LogField("ending", .word("exited_0")),
                    LogField("error_bytes", .count(5)),
                ])
        ])
}

@MainActor @Test(.timeLimit(.minutes(1))) func aLineUpToTheCapIsReadAndALongerOneIsBad() async {
    let object = Array(#"{"ok": true}"#.utf8)
    let atCap = object + Array(repeating: UInt8(ascii: " "), count: 1_048_576 - object.count)
    let output = atCap + [10] + atCap + [UInt8(ascii: " "), 10]
    let rig = LongRig(.exits(code: 0, output: output, errorBytes: 0))
    guard let step = await rig.start(.serviceUpdate) else { return }
    #expect(await step.next() == .line(["ok": .bool(true)]))
    #expect(await step.next() == .badLine)
}

@MainActor @Test(.timeLimit(.minutes(1))) func theStepEndsAtItsTimeLimitFromTheTable() async {
    let rig = LongRig(.hangs)
    guard let step = await rig.start(.modelDownload, fetch) else { return }
    // A time limit cancels the test, and a loop that never asks would hold
    // it for ever.
    while rig.clock.waitCount == 0, !Task.isCancelled {
        await Task.yield()
    }
    async let event = step.next()
    rig.clock.advance(by: 6 * 3600 - 1)
    #expect(rig.clock.waitCount == 1)
    rig.clock.advance(by: 1)
    #expect(await event == .ended(.tookTooLong))
}

@MainActor @Test(.timeLimit(.minutes(1))) func theReaderHasNoLimitAndEndsWhenItsInputCloses() async
{
    let rig = LongRig(.echoes)
    let socket = AppMadePath("/Users/made-up/Library/Lamplighter/reader.sock")
    guard let step = await rig.start(.readerStart, [.appPath(socket)]) else { return }
    await step.closeInput()
    #expect(await step.next() == .ended(.exited(code: 0)))
}

@MainActor @Test(.timeLimit(.minutes(1))) func stopEndsTheStep() async {
    let rig = LongRig(.hangs)
    guard
        let step = await rig.start(
            .siteSignIn, [.host("news.example.org", from: ["news.example.org"])])
    else { return }
    await step.stop()
    #expect(await step.next() == .ended(.stopped))
}

@MainActor @Test func aLongStepRunsOnlyAsALongStepAndByTheSameRules() async {
    let rig = LongRig(.hangs)
    #expect(await rig.runner.start(.serviceStart, from: .main) == .refused(.otherForm))
    let refused = await rig.runner.start(.serviceUpdate, from: .trial)
    #expect(refused == .refused(.notFromThisSource))
    let unfit = await rig.runner.start(
        .modelDownload, [.name("other", from: ["made-up"])], from: .main)
    #expect(unfit == .refused(.argumentDoesNotFit))
    #expect(await rig.commands.starts.isEmpty)
}

@MainActor @Test func aLongProgramThatCannotStartIsNotRun() async {
    let rig = LongRig(.hangs)
    let bare = StepRunner(
        commandPath: commandPath, checkoutFolder: checkout,
        commands: ScriptedCommands(clock: rig.clock, programs: [:]),
        files: rig.tree, log: rig.log, notSetUp: { false })
    #expect(await bare.start(.serviceUpdate, from: .main) == .refused(.couldNotStart))
}

/// What a start gave, as a value a test can compare.
private enum StartSeen: Equatable {
    case started
    case refused(StepRefusal)
}

private func == (start: LongStepStart, seen: StartSeen) -> Bool {
    switch start {
    case .running: seen == .started
    case .notRun(let refusal): seen == .refused(refusal)
    }
}

/// A command runner that starts nothing and keeps the time limit and the cap
/// each start was given.
private actor LimitsKept: CommandRunner {
    var kept: [(timeLimit: Double?, cap: Int)] = []

    func run(_ command: Command, input: [UInt8], timeLimit: Double, outputCap: Int) async
        -> ShortRun
    {
        kept.append((timeLimit, outputCap))
        return ShortRun(ending: .couldNotStart, output: [], outputCut: false, errorByteCount: 0)
    }

    func start(_ command: Command, input: [UInt8], timeLimit: Double?, lineCap: Int) async
        -> LongRunStart
    {
        kept.append((timeLimit, lineCap))
        return .couldNotStart
    }
}

@MainActor @Test func eachLongStepGetsItsTimeLimitAndTheLineCap() async {
    let rig = LongRig(.hangs)
    let limits = LimitsKept()
    let runner = StepRunner(
        commandPath: commandPath, checkoutFolder: checkout, commands: limits, files: rig.tree,
        log: rig.log, notSetUp: { false })
    let socket = AppMadePath("/Users/made-up/Library/Lamplighter/reader.sock")
    let cases: [(Step, [StepArgument], Double?)] = [
        (.serviceUpdate, [], 2700),
        (.connectorSignIn, [.name("made-up-mail", from: ["made-up-mail"])], 600),
        (.siteSignIn, [.host("news.example.org", from: ["news.example.org"])], 600),
        (.chatGptSignIn, [], 600),
        (.modelDownload, fetch, 21600),
        (.modelAdd, [.pickedFile("/made/up.gguf")], 3600),
        (.readerStart, [.appPath(socket)], nil),
    ]
    for (step, arguments, _) in cases {
        _ = await runner.start(step, arguments, from: .main)
    }
    let kept = await limits.kept
    #expect(kept.map(\.timeLimit) == cases.map(\.2))
    #expect(kept.allSatisfy { $0.cap == 1_048_576 })
}

@MainActor @Test(.timeLimit(.minutes(1))) func aLongStepEndsWithWhatItsLastResultLineSays() async {
    let lines =
        "{\"done_bytes\": 10}\nnot json\n{\"ok\": false, \"reason\": \"early\"}\n"
        + "{\"done_bytes\": 20}\n{\"ok\": true, \"version\": \"made-up\"}\n"
    let done = LongRig(.exits(code: 0, output: Array(lines.utf8), errorBytes: 0))
    guard let step = await done.start(.modelDownload, fetch) else { return }
    #expect(await step.untilEnded() == .done(["version": .string("made-up")]))

    let failed = "{\"ok\": false, \"reason\": \"no_space\", \"message\": \"made-up\"}\n"
    let failing = LongRig(.exits(code: 1, output: Array(failed.utf8), errorBytes: 0))
    guard let failedStep = await failing.start(.modelDownload, fetch) else { return }
    #expect(
        await failedStep.untilEnded()
            == .failed(
                StepFailure(reason: "no_space", message: "made-up", ending: .exited(code: 1))))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aLongStepWithNoResultLineGaveNothingToRead() async {
    let progress = Array("{\"done_bytes\": 10}\n".utf8)
    let rig = LongRig(.exits(code: 0, output: progress, errorBytes: 0))
    guard let step = await rig.start(.modelDownload, fetch) else { return }
    #expect(
        await step.untilEnded()
            == .failed(
                StepFailure(reason: StepReason.badOutput, message: nil, ending: .exited(code: 0))))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aLongStepThatRunsOutOfTimeTookTooLong() async {
    let rig = LongRig(.hangs)
    guard let step = await rig.start(.modelDownload, fetch) else { return }
    while rig.clock.waitCount == 0, !Task.isCancelled {
        await Task.yield()
    }
    async let outcome = step.untilEnded()
    rig.clock.advance(by: 6 * 3600)
    #expect(
        await outcome
            == .failed(
                StepFailure(reason: StepReason.tookTooLong, message: nil, ending: .tookTooLong)))
}

private let account: [StepArgument] = [.name("made-up-mail", from: ["made-up-mail"])]

@MainActor @Test(.timeLimit(.minutes(1)))
func whatIsTypedForASignInGoesToStandardInputOnlyAndTheHolderIsCleared() async {
    let rig = LongRig(.exits(code: 0, output: Array("{\"ok\": true}\n".utf8), errorBytes: 0))
    let typed = Array("made-up-client\nmade-up-marker\n".utf8)
    let holder = SecretHolder(typed)
    guard let step = await rig.start(.connectorSignIn, account, secret: holder) else { return }
    #expect(holder.isEmpty)
    #expect(await step.untilEnded() == .done([:]))
    let start = await rig.commands.starts.first
    #expect(start?.input == typed)
    #expect(start?.command.arguments == ["connectors", "sign-in", "made-up-mail", "--json"])
    #expect(!"\(rig.log.events)".contains("marker"))
}

// The made-up program ends only when its input closes, so each of these two
// would wait for ever if the runner left the input open.

@MainActor @Test(.timeLimit(.minutes(1)))
func aSignInsInputEndsAfterWhatWasTyped() async {
    let rig = LongRig(.echoes)
    let holder = SecretHolder(Array("{\"ok\": true}\n".utf8))
    guard let step = await rig.start(.connectorSignIn, account, secret: holder) else { return }
    #expect(await step.untilEnded() == .done([:]))
}

@MainActor @Test(.timeLimit(.minutes(1)))
func aSignInWithNothingTypedIsStartedWithItsInputEnded() async {
    let rig = LongRig(.echoes)
    guard let step = await rig.start(.connectorSignIn, account) else { return }
    #expect(await step.next() == .ended(.exited(code: 0)))
    #expect(await rig.commands.starts.first?.input == [])
}

@MainActor @Test(.timeLimit(.minutes(1)))
func aLongStepThatReadsNoSecretRefusesOneAndTheHolderIsCleared() async {
    let rig = LongRig(.hangs)
    let holder = SecretHolder(Array("made up".utf8))
    let start = await rig.runner.start(.modelDownload, fetch, secret: holder, from: .main)
    guard case .notRun(.secretDoesNotFit) = start else {
        Issue.record("A download given a secret started")
        return
    }
    #expect(holder.isEmpty)
    #expect(await rig.commands.starts.isEmpty)
}
