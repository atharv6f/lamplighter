// The checks every `CommandRunner` passes: the Mac's, which starts real
// programs, and the scripted one alike.

import Ports
import Testing

/// A runner to check, with four programs that behave alike on every runner.
public struct CommandRunnerSetup: Sendable {
    /// The runner.
    public let runner: any CommandRunner
    /// Copies its standard input to its standard output, and exits with 0 once
    /// its input closes.
    public let echo: Command
    /// Writes `out` to standard output and `error` to standard error, then
    /// exits with 3.
    public let fail: Command
    /// Never ends by itself.
    public let hang: Command
    /// A program that is not there.
    public let missing: Command
    /// Lets that many seconds pass, for a time limit to be reached: a real
    /// runner needs nothing, a runner on a hand-moved clock moves it.
    public let passTime: @Sendable (Double) async -> Void

    /// Gathers what the checks need.
    public init(
        runner: any CommandRunner, echo: Command, fail: Command, hang: Command, missing: Command,
        passTime: @escaping @Sendable (Double) async -> Void
    ) {
        self.runner = runner
        self.echo = echo
        self.fail = fail
        self.hang = hang
        self.missing = missing
        self.passTime = passTime
    }
}

/// Runs every check of `CommandRunner` on the setup.
public func checkCommandRunner(_ setup: CommandRunnerSetup) async {
    await aShortRunGivesItsOutputAndExitCode(setup)
    await standardErrorIsCountedNotKept(setup)
    await outputPastTheCapIsCut(setup)
    await aShortRunPastItsLimitIsEnded(setup)
    await aMissingProgramDoesNotStart(setup)
    await aLongRunGivesLinesUntilItsInputCloses(setup)
    await aLongLineIsCutAndTheRunGoesOn(setup)
    await aLongRunEndsByItselfOrWhenStopped(setup)
    await aLongRunPastItsLimitIsEnded(setup)
}

private let limit = 0.5
/// For a program that ends by itself. It is this long because a busy machine
/// has taken more than ten seconds to run one, beside every other test.
private let unreached = 50.0
private let cap = 100

private func aShortRunGivesItsOutputAndExitCode(_ setup: CommandRunnerSetup) async {
    let input = Array("made-up input\nwith two lines\n".utf8)
    let run = await setup.runner.run(setup.echo, input: input, timeLimit: unreached, outputCap: cap)
    #expect(
        run
            == ShortRun(
                ending: .exited(code: 0), output: input, outputCut: false, errorByteCount: 0))
}

private func standardErrorIsCountedNotKept(_ setup: CommandRunnerSetup) async {
    let run = await setup.runner.run(setup.fail, input: [], timeLimit: unreached, outputCap: cap)
    #expect(
        run
            == ShortRun(
                ending: .exited(code: 3), output: Array("out".utf8), outputCut: false,
                errorByteCount: 5))
}

private func outputPastTheCapIsCut(_ setup: CommandRunnerSetup) async {
    let input = Array("0123456789".utf8)
    let run = await setup.runner.run(setup.echo, input: input, timeLimit: unreached, outputCap: 4)
    #expect(
        run
            == ShortRun(
                ending: .exited(code: 0), output: Array("0123".utf8), outputCut: true,
                errorByteCount: 0))
}

private func aShortRunPastItsLimitIsEnded(_ setup: CommandRunnerSetup) async {
    let runner = setup.runner
    let hang = setup.hang
    let running = Task { await runner.run(hang, input: [], timeLimit: limit, outputCap: cap) }
    await setup.passTime(limit)
    let run = await running.value
    #expect(run.ending == .tookTooLong)
}

private func aMissingProgramDoesNotStart(_ setup: CommandRunnerSetup) async {
    let run = await setup.runner.run(setup.missing, input: [], timeLimit: unreached, outputCap: cap)
    #expect(
        run == ShortRun(ending: .couldNotStart, output: [], outputCut: false, errorByteCount: 0))
    guard
        case .couldNotStart = await setup.runner.start(
            setup.missing, input: [], timeLimit: nil, lineCap: cap)
    else {
        Issue.record("A missing program started")
        return
    }
}

private func start(
    _ setup: CommandRunnerSetup, _ command: Command, input: String = "",
    timeLimit: Double? = nil, lineCap: Int = cap
) async -> (any LongRun)? {
    let started = await setup.runner.start(
        command, input: Array(input.utf8), timeLimit: timeLimit, lineCap: lineCap)
    guard case .started(let run) = started else {
        Issue.record("A program that is there did not start")
        return nil
    }
    return run
}

private func aLongRunGivesLinesUntilItsInputCloses(_ setup: CommandRunnerSetup) async {
    guard let run = await start(setup, setup.echo, input: "one\ntwo\nlast") else { return }
    #expect(await run.next() == .line(Array("one".utf8)))
    #expect(await run.next() == .line(Array("two".utf8)))
    await run.closeInput()
    #expect(await run.next() == .line(Array("last".utf8)))
    #expect(await run.next() == .ended(.exited(code: 0), errorByteCount: 0))
    #expect(await run.next() == .ended(.exited(code: 0), errorByteCount: 0))
    await run.closeInput()
    await run.stop()
    #expect(await run.next() == .ended(.exited(code: 0), errorByteCount: 0))
}

private func aLongLineIsCutAndTheRunGoesOn(_ setup: CommandRunnerSetup) async {
    let input = "fits\nmuch too long\nfits too\n"
    guard let run = await start(setup, setup.echo, input: input, lineCap: 8) else { return }
    #expect(await run.next() == .line(Array("fits".utf8)))
    #expect(await run.next() == .lineCut)
    #expect(await run.next() == .line(Array("fits too".utf8)))
    await run.closeInput()
    #expect(await run.next() == .ended(.exited(code: 0), errorByteCount: 0))
}

private func aLongRunEndsByItselfOrWhenStopped(_ setup: CommandRunnerSetup) async {
    guard let failing = await start(setup, setup.fail) else { return }
    #expect(await failing.next() == .line(Array("out".utf8)))
    #expect(await failing.next() == .ended(.exited(code: 3), errorByteCount: 5))
    guard let run = await start(setup, setup.hang) else { return }
    await run.stop()
    await run.stop()
    #expect(await run.next() == .ended(.stopped, errorByteCount: 0))
    #expect(await run.next() == .ended(.stopped, errorByteCount: 0))
}

private func aLongRunPastItsLimitIsEnded(_ setup: CommandRunnerSetup) async {
    guard let run = await start(setup, setup.hang, timeLimit: limit) else { return }
    let waiting = Task { await run.next() }
    await setup.passTime(limit)
    #expect(await waiting.value == .ended(.tookTooLong, errorByteCount: 0))
}
