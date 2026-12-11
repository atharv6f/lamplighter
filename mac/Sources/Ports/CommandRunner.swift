// The port that starts programs. Only the step runner calls it, and only the
// step runner's file builds the `Command` it takes, so no other code can start
// a program of its own choosing.

/// One program to run, with everything it is given.
///
/// A source test allows one file of the core to build one.
public struct Command: Sendable, Equatable {
    /// The program, by its full path. No list of folders is searched for it.
    public let program: String
    /// The arguments, one item each. No shell reads them, so a space or a quote
    /// in one is only a character.
    public let arguments: [String]
    /// The folder the program starts in.
    public let folder: String
    /// The whole environment the program gets. Nothing of the app's own passes
    /// through.
    public let environment: [String: String]

    /// Gathers a program and what it is given.
    public init(
        program: String, arguments: [String], folder: String, environment: [String: String]
    ) {
        self.program = program
        self.arguments = arguments
        self.folder = folder
        self.environment = environment
    }
}

/// Runs programs, each in a process group of its own.
///
/// What a caller can rely on:
/// - A program is started at its full path, with exactly the arguments and the
///   environment of its `Command`, in its folder. It gets the input bytes on
///   its standard input.
/// - Standard error is read to its end and counted. Its bytes are never kept or
///   given, since a tool's error text can hold a path, a name or a piece of what
///   was typed.
/// - Both outputs are always read to their end, so a program never stops on a
///   full pipe, even after its output passed the cap.
/// - At a time limit, and on `stop`, every program of the group is asked to end
///   and is killed soon after if it has not. Programs it started end with it.
public protocol CommandRunner: Sendable {
    /// Runs a program to its end. Its standard input gets the bytes and is then
    /// closed. Standard output is kept up to `outputCap` bytes.
    func run(_ command: Command, input: [UInt8], timeLimit: Double, outputCap: Int) async
        -> ShortRun

    /// Starts a program whose output is read line by line. Its standard input
    /// gets the bytes and is held open until `closeInput`. With no time limit it
    /// runs until it ends or is stopped.
    func start(_ command: Command, input: [UInt8], timeLimit: Double?, lineCap: Int) async
        -> LongRunStart
}

/// How a run ended.
public enum RunEnding: Sendable, Equatable {
    /// The program ended by itself with this exit code.
    case exited(code: Int)
    /// The program was ended by this signal, not by the runner.
    case signalled(Int)
    /// The time limit came first, and the group was ended.
    case tookTooLong
    /// The caller stopped it, and the group was ended.
    case stopped
    /// The program could not be started: it is not there, or may not be run.
    case couldNotStart
}

/// What a run to its end gave.
public struct ShortRun: Sendable, Equatable {
    /// How it ended.
    public let ending: RunEnding
    /// Standard output, at most the cap.
    public let output: [UInt8]
    /// Whether more output came than the cap. The rest was read and dropped.
    public let outputCut: Bool
    /// How many bytes came on standard error.
    public let errorByteCount: Int

    /// Gathers what a run gave.
    public init(ending: RunEnding, output: [UInt8], outputCut: Bool, errorByteCount: Int) {
        self.ending = ending
        self.output = output
        self.outputCut = outputCut
        self.errorByteCount = errorByteCount
    }
}

/// What came of starting a program that runs long.
public enum LongRunStart: Sendable {
    /// It runs.
    case started(any LongRun)
    /// It could not be started.
    case couldNotStart
}

/// A program that runs long.
///
/// What a caller can rely on:
/// - `next` gives each line of standard output in order, without its line
///   feed, then `.ended` once the program has ended and both outputs were read
///   to their end, and only `.ended` from then on.
/// - A line longer than the cap gives `.lineCut` once, in its place, and its
///   bytes are dropped. The program goes on.
/// - Output after the last line feed counts as a last line.
/// - `closeInput` and `stop` may be called at any time and more than once.
///   Only one `next` waits at a time.
public protocol LongRun: Sendable {
    /// Gives the next line, or how the run ended, waiting for it.
    func next() async -> LongRunEvent
    /// Closes the program's standard input.
    func closeInput() async
    /// Ends the program's group. A run that has ended already stays as it ended.
    func stop() async
}

/// One thing a program that runs long gave.
public enum LongRunEvent: Sendable, Equatable {
    /// One line of standard output, without its line feed.
    case line([UInt8])
    /// A line longer than the cap came. Its bytes were dropped.
    case lineCut
    /// The program ended, and both outputs were read to their end.
    case ended(RunEnding, errorByteCount: Int)
}
