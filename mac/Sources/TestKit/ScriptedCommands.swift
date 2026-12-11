// A command runner that starts nothing: each made-up program does what its
// script says, and every start is kept for a test to look at.

import Ports

/// What one made-up program does.
public enum ScriptedProgram: Sendable {
    /// Writes the output and that many bytes of error, then exits with the code.
    case exits(code: Int, output: [UInt8], errorBytes: Int)
    /// Copies its input to its output, and exits with 0 once its input closes.
    case echoes
    /// Never ends by itself.
    case hangs
}

/// One program the runner was asked to start.
public struct ScriptedStart: Sendable, Equatable {
    /// The command, as it was given.
    public let command: Command
    /// The bytes given on its standard input.
    public let input: [UInt8]

    /// Gathers a command and its input.
    public init(command: Command, input: [UInt8]) {
        self.command = command
        self.input = input
    }
}

/// A fake `CommandRunner`. A program is found by its path in the scripts, and a
/// path with no script cannot be started. Time limits are counted on the clock
/// it was given.
public actor ScriptedCommands: CommandRunner {
    private let clock: any Clock
    private let programs: [String: ScriptedProgram]
    /// Every start, in order, also of programs that could not be started.
    public private(set) var starts: [ScriptedStart] = []

    /// Makes a runner with a script for each made-up program's path.
    public init(clock: any Clock, programs: [String: ScriptedProgram]) {
        self.clock = clock
        self.programs = programs
    }

    /// Runs the made-up program to its end.
    public func run(_ command: Command, input: [UInt8], timeLimit: Double, outputCap: Int) async
        -> ShortRun
    {
        starts.append(ScriptedStart(command: command, input: input))
        let (ending, output, errorBytes): (RunEnding, [UInt8], Int)
        switch programs[command.program] {
        case nil:
            (ending, output, errorBytes) = (.couldNotStart, [], 0)
        case .exits(let code, let written, let errors):
            (ending, output, errorBytes) = (.exited(code: code), written, errors)
        case .echoes:
            (ending, output, errorBytes) = (.exited(code: 0), input, 0)
        case .hangs:
            _ = await clock.wait(seconds: timeLimit)
            (ending, output, errorBytes) = (.tookTooLong, [], 0)
        }
        return ShortRun(
            ending: ending, output: Array(output.prefix(outputCap)),
            outputCut: output.count > outputCap, errorByteCount: errorBytes)
    }

    /// Starts the made-up program.
    public func start(_ command: Command, input: [UInt8], timeLimit: Double?, lineCap: Int) async
        -> LongRunStart
    {
        starts.append(ScriptedStart(command: command, input: input))
        guard let program = programs[command.program] else { return .couldNotStart }
        let run = ScriptedLongRun(lineCap: lineCap)
        await run.begin(program, input: input)
        if let timeLimit {
            await run.endAfter(timeLimit, on: clock)
        }
        return .started(run)
    }
}

/// One made-up program that runs long.
private actor ScriptedLongRun: LongRun {
    private let lineCap: Int
    private let events = Mailbox<LongRunEvent>()
    private var ending: LongRunEvent?
    /// Output after the last line feed, given as a last line when the input
    /// closes. Only an echoing program has any.
    private var heldBack: [UInt8]?
    private var limit: Task<Void, Never>?

    init(lineCap: Int) {
        self.lineCap = lineCap
    }

    func begin(_ program: ScriptedProgram, input: [UInt8]) async {
        switch program {
        case .exits(let code, let output, let errorBytes):
            await give(lines(of: output))
            await end(.exited(code: code), errorBytes: errorBytes)
        case .echoes:
            var whole = input.split(separator: 10, omittingEmptySubsequences: false)
            heldBack = Array(whole.removeLast())
            await give(whole.map(Array.init))
        case .hangs:
            break
        }
    }

    func endAfter(_ seconds: Double, on clock: any Clock) {
        guard ending == nil else { return }
        limit = Task {
            if await clock.wait(seconds: seconds) {
                await self.end(.tookTooLong, errorBytes: 0)
            }
        }
    }

    func next() async -> LongRunEvent {
        if let event = await events.take() {
            return event
        }
        guard let ending else {
            preconditionFailure("The mailbox closed before the run ended")
        }
        return ending
    }

    func closeInput() async {
        guard let rest = heldBack else { return }
        heldBack = nil
        await give(rest.isEmpty ? [] : [rest])
        await end(.exited(code: 0), errorBytes: 0)
    }

    func stop() async {
        await end(.stopped, errorBytes: 0)
    }

    private func give(_ lines: [[UInt8]]) async {
        for line in lines {
            await events.put(line.count > lineCap ? .lineCut : .line(line))
        }
    }

    private func end(_ how: RunEnding, errorBytes: Int) async {
        guard ending == nil else { return }
        let event = LongRunEvent.ended(how, errorByteCount: errorBytes)
        ending = event
        heldBack = nil
        limit?.cancel()
        await events.put(event)
        await events.close()
    }
}

/// The lines of an output, the last one also when no line feed ends it.
private func lines(of output: [UInt8]) -> [[UInt8]] {
    var parts = output.split(separator: 10, omittingEmptySubsequences: false).map(Array.init)
    if parts.last == [] {
        parts.removeLast()
    }
    return parts
}
