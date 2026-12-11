// The app's way to start programs: the only place in the app that does. Each
// program starts in a process group of its own, with only its three standard
// streams open, so ending the group ends every program it started, and no
// program gets a file the app has open, such as the link's socket.

import Darwin
import Foundation
import Ports

/// Starts programs with the system's own `posix_spawn`, which can put a
/// program in a group of its own; Foundation's `Process` cannot.
public struct ProcessRunner: CommandRunner {
    /// The runner.
    public init() {}

    /// Runs the program to its end, keeping its output up to the cap.
    public func run(_ command: Command, input: [UInt8], timeLimit: Double, outputCap: Int) async
        -> ShortRun
    {
        let output = CappedOutput(cap: outputCap)
        guard let child = Child.start(command, onOutput: output.add) else {
            return ShortRun(ending: .couldNotStart, output: [], outputCut: false, errorByteCount: 0)
        }
        child.write(input)
        child.closeInput()
        let timer = child.endAfter(timeLimit)
        let (ending, errorBytes) = await child.ended()
        timer.cancel()
        let (bytes, cut) = output.taken()
        return ShortRun(ending: ending, output: bytes, outputCut: cut, errorByteCount: errorBytes)
    }

    /// Starts the program, whose output is then read line by line.
    public func start(_ command: Command, input: [UInt8], timeLimit: Double?, lineCap: Int) async
        -> LongRunStart
    {
        let lines = LineQueue(cap: lineCap)
        guard let child = Child.start(command, onOutput: lines.add) else { return .couldNotStart }
        child.write(input)
        let timer = timeLimit.map(child.endAfter)
        Task {
            let (ending, errorBytes) = await child.ended()
            timer?.cancel()
            lines.end(.ended(ending, errorByteCount: errorBytes))
        }
        return .started(RunningProgram(child: child, lines: lines))
    }
}

/// A program that runs long, as the port gives it.
private struct RunningProgram: LongRun {
    let child: Child
    let lines: LineQueue

    func next() async -> LongRunEvent {
        await lines.next()
    }

    func closeInput() async {
        child.closeInput()
    }

    func stop() async {
        child.endGroup(because: .stopped)
    }
}

/// Standard output kept up to a cap. What comes past the cap is read and
/// dropped, so the program never stops on a full pipe.
private final class CappedOutput: @unchecked Sendable {
    private let lock = NSLock()
    private let cap: Int
    private var bytes: [UInt8] = []
    private var cut = false

    init(cap: Int) {
        self.cap = cap
    }

    func add(_ chunk: [UInt8]) {
        lock.withLock {
            let room = max(cap - bytes.count, 0)
            bytes += chunk.prefix(room)
            if chunk.count > room { cut = true }
        }
    }

    func taken() -> ([UInt8], Bool) {
        lock.withLock { (bytes, cut) }
    }
}

/// Standard output cut into lines, waiting for the caller to take them, then
/// how the run ended, given again for every later ask.
private final class LineQueue: @unchecked Sendable {
    private let lock = NSLock()
    private var cutter: LineCutter
    private var queued: [LongRunEvent] = []
    private var last: LongRunEvent?
    private var waiting: CheckedContinuation<LongRunEvent, Never>?

    init(cap: Int) {
        cutter = LineCutter(cap: cap)
    }

    func add(_ chunk: [UInt8]) {
        lock.withLock { hand(cutter.take(chunk)) }
    }

    /// Output after the last line feed counts as a last line.
    func end(_ ending: LongRunEvent) {
        lock.withLock {
            hand(cutter.finish())
            last = ending
            if let waiter = waiting {
                waiting = nil
                waiter.resume(returning: queued.isEmpty ? ending : queued.removeFirst())
            }
        }
    }

    func next() async -> LongRunEvent {
        await withCheckedContinuation { continuation in
            lock.withLock {
                if !queued.isEmpty {
                    continuation.resume(returning: queued.removeFirst())
                } else if let last {
                    continuation.resume(returning: last)
                } else {
                    precondition(waiting == nil, "Two tasks waited for one program's lines")
                    waiting = continuation
                }
            }
        }
    }

    /// Called with the lock held.
    private func hand(_ events: [LongRunEvent]) {
        for event in events {
            if let waiter = waiting {
                waiting = nil
                waiter.resume(returning: event)
            } else {
                queued.append(event)
            }
        }
    }
}

/// Cuts bytes into lines at line feeds. A line longer than the cap gives one
/// `lineCut`, and its bytes up to the next line feed are dropped.
struct LineCutter {
    let cap: Int
    private var current: [UInt8] = []
    private var cutting = false

    init(cap: Int) {
        self.cap = cap
    }

    /// The lines the bytes finish.
    mutating func take(_ bytes: [UInt8]) -> [LongRunEvent] {
        var events: [LongRunEvent] = []
        for byte in bytes {
            if byte == UInt8(ascii: "\n") {
                if !cutting { events.append(.line(current)) }
                cutting = false
                current = []
            } else if cutting {
                continue
            } else if current.count == cap {
                cutting = true
                current = []
                events.append(.lineCut)
            } else {
                current.append(byte)
            }
        }
        return events
    }

    /// The last line, when output ended without a line feed.
    mutating func finish() -> [LongRunEvent] {
        defer { current = [] }
        return cutting || current.isEmpty ? [] : [.line(current)]
    }
}

/// One started program and its group: its standard streams, its end, and the
/// signals that end it.
private final class Child: @unchecked Sendable {
    private let lock = NSLock()
    private let pid: pid_t
    private let input: Int32
    private var inputClosed = false
    /// Writing to the program and closing its input happen in order here.
    private let inputQueue = DispatchQueue(label: "program input")
    private var stopReason: RunEnding?
    private var status: Int32?
    private var streamsOpen = 2
    private var errorBytes = 0
    private var endWaiters: [CheckedContinuation<(RunEnding, Int), Never>] = []

    private init(pid: pid_t, input: Int32) {
        self.pid = pid
        self.input = input
    }

    /// Starts the program, or gives nil when it could not be started. Its
    /// output goes to `onOutput` as it comes; its error stream is counted.
    static func start(_ command: Command, onOutput: @escaping @Sendable ([UInt8]) -> Void)
        -> Child?
    {
        guard let pipes = Pipes.open() else { return nil }
        guard let pid = spawn(command, pipes) else {
            pipes.closeAll()
            return nil
        }
        pipes.closeChildEnds()
        let child = Child(pid: pid, input: pipes.inputWrite)
        child.readToEnd(pipes.outputRead, each: onOutput)
        child.readToEnd(pipes.errorRead) { chunk in child.countError(chunk.count) }
        child.reapWhenItEnds()
        return child
    }

    /// Writes the bytes to the program's standard input, on a thread of its
    /// own, since the program may not read them at once.
    func write(_ bytes: [UInt8]) {
        inputQueue.async { [input] in
            var sent = 0
            while sent < bytes.count {
                let wrote = bytes[sent...].withUnsafeBytes {
                    Darwin.write(input, $0.baseAddress, $0.count)
                }
                if wrote > 0 {
                    sent += wrote
                } else if wrote < 0 && errno == EINTR {
                    continue
                } else {
                    return
                }
            }
        }
    }

    /// Closes the program's standard input once what was written has gone.
    func closeInput() {
        inputQueue.async { [self] in
            let first = lock.withLock {
                defer { inputClosed = true }
                return !inputClosed
            }
            if first { close(input) }
        }
    }

    /// Ends the group when the time limit passes, unless the timer is
    /// cancelled first.
    func endAfter(_ seconds: Double) -> Task<Void, Never> {
        Task { [self] in
            guard (try? await Task.sleep(for: .seconds(seconds))) != nil else { return }
            endGroup(because: .tookTooLong)
        }
    }

    /// Asks every program of the group to end, and kills the group a second
    /// later if the program has not ended. A run that ended already stays as
    /// it ended.
    func endGroup(because reason: RunEnding) {
        let first = lock.withLock {
            guard status == nil, stopReason == nil else { return false }
            stopReason = reason
            return true
        }
        guard first else { return }
        kill(-pid, SIGTERM)
        DispatchQueue.global().asyncAfter(deadline: .now() + 1) { [self] in killUntilReaped() }
    }

    /// macOS can drop a kill it reports as sent, so the kill is sent again
    /// every tenth of a second until the program is reaped.
    private func killUntilReaped() {
        guard lock.withLock({ status == nil }) else { return }
        kill(-pid, SIGKILL)
        DispatchQueue.global().asyncAfter(deadline: .now() + 0.1) { [self] in killUntilReaped() }
    }

    /// How the run ended and how many bytes came on standard error, once the
    /// program is reaped and both its outputs were read to their end.
    func ended() async -> (RunEnding, Int) {
        await withCheckedContinuation { continuation in
            lock.withLock {
                if let result = resultIfDone() {
                    continuation.resume(returning: result)
                } else {
                    endWaiters.append(continuation)
                }
            }
        }
    }

    /// Called with the lock held.
    private func resultIfDone() -> (RunEnding, Int)? {
        guard let status, streamsOpen == 0 else { return nil }
        return (stopReason ?? Self.ending(of: status), errorBytes)
    }

    /// The run's ending from the status `waitpid` gave: the low seven bits
    /// are the signal that ended it, or zero when it exited, and then the
    /// next eight bits are its exit code. Swift does not bring in the C
    /// macros that read it.
    private static func ending(of status: Int32) -> RunEnding {
        let signal = status & 0x7F
        return signal == 0 ? .exited(code: Int((status >> 8) & 0xFF)) : .signalled(Int(signal))
    }

    private func countError(_ count: Int) {
        lock.withLock { errorBytes += count }
    }

    /// Reads a stream to its end on a thread of its own, since a read waits.
    private func readToEnd(_ stream: Int32, each: @escaping @Sendable ([UInt8]) -> Void) {
        DispatchQueue.global().async { [self] in
            var buffer = [UInt8](repeating: 0, count: 65_536)
            while true {
                let count = buffer.withUnsafeMutableBytes { read(stream, $0.baseAddress, $0.count) }
                if count > 0 {
                    each(Array(buffer[..<count]))
                } else if count < 0 && errno == EINTR {
                    continue
                } else {
                    break
                }
            }
            close(stream)
            finishOne { streamsOpen -= 1 }
        }
    }

    /// Waits for the program to end, then ends whatever it left running in
    /// its group, which could hold its outputs open and keep them from
    /// ending.
    private func reapWhenItEnds() {
        DispatchQueue.global().async { [self] in
            var result: Int32 = 0
            while waitpid(pid, &result, 0) < 0 && errno == EINTR {}
            kill(-pid, SIGKILL)
            finishOne { status = result }
        }
    }

    /// Records one part of the end, and answers the waiters once all are in.
    private func finishOne(_ change: () -> Void) {
        let done = lock.withLock {
            () -> (
                waiters: [CheckedContinuation<(RunEnding, Int), Never>], result: (RunEnding, Int)
            )? in
            change()
            guard let result = resultIfDone() else { return nil }
            defer { endWaiters = [] }
            return (endWaiters, result)
        }
        guard let done else { return }
        for waiter in done.waiters { waiter.resume(returning: done.result) }
    }

    /// Starts the program in a new group, with the three pipes as its
    /// standard streams and every other file closed, in its folder, with
    /// exactly its arguments and environment.
    private static func spawn(_ command: Command, _ pipes: Pipes) -> pid_t? {
        var attributes: posix_spawnattr_t?
        posix_spawnattr_init(&attributes)
        defer { posix_spawnattr_destroy(&attributes) }
        let flags =
            POSIX_SPAWN_SETPGROUP | POSIX_SPAWN_CLOEXEC_DEFAULT | POSIX_SPAWN_SETSIGMASK
            | POSIX_SPAWN_SETSIGDEF
        posix_spawnattr_setflags(&attributes, Int16(flags))
        posix_spawnattr_setpgroup(&attributes, 0)
        var noSignalsBlocked = sigset_t()
        sigemptyset(&noSignalsBlocked)
        posix_spawnattr_setsigmask(&attributes, &noSignalsBlocked)
        var everySignalAsDefault = sigset_t()
        sigfillset(&everySignalAsDefault)
        posix_spawnattr_setsigdefault(&attributes, &everySignalAsDefault)

        var actions: posix_spawn_file_actions_t?
        posix_spawn_file_actions_init(&actions)
        defer { posix_spawn_file_actions_destroy(&actions) }
        posix_spawn_file_actions_adddup2(&actions, pipes.inputRead, 0)
        posix_spawn_file_actions_adddup2(&actions, pipes.outputWrite, 1)
        posix_spawn_file_actions_adddup2(&actions, pipes.errorWrite, 2)
        posix_spawn_file_actions_addchdir_np(&actions, command.folder)

        let arguments = ([command.program] + command.arguments).map { strdup($0) } + [nil]
        let environment = command.environment.map { strdup("\($0.key)=\($0.value)") } + [nil]
        defer { (arguments + environment).forEach { free($0) } }
        var pid = pid_t()
        let failed = posix_spawn(
            &pid, command.program, &actions, &attributes, arguments, environment)
        return failed == 0 ? pid : nil
    }
}

/// The three pipes of a program's standard streams.
private struct Pipes {
    let inputRead: Int32
    let inputWrite: Int32
    let outputRead: Int32
    let outputWrite: Int32
    let errorRead: Int32
    let errorWrite: Int32

    /// Opens the pipes. A write to a program that has ended gives an error
    /// rather than the signal that would end the app.
    static func open() -> Pipes? {
        var input: [Int32] = [0, 0]
        var output: [Int32] = [0, 0]
        var error: [Int32] = [0, 0]
        guard pipe(&input) == 0 else { return nil }
        guard pipe(&output) == 0 else {
            input.forEach { close($0) }
            return nil
        }
        guard pipe(&error) == 0 else {
            (input + output).forEach { close($0) }
            return nil
        }
        _ = fcntl(input[1], F_SETNOSIGPIPE, 1)
        return Pipes(
            inputRead: input[0], inputWrite: input[1], outputRead: output[0],
            outputWrite: output[1], errorRead: error[0], errorWrite: error[1])
    }

    /// Closes the ends the program now holds.
    func closeChildEnds() {
        [inputRead, outputWrite, errorWrite].forEach { close($0) }
    }

    /// Closes every end, when the program did not start.
    func closeAll() {
        [inputRead, inputWrite, outputRead, outputWrite, errorRead, errorWrite].forEach {
            close($0)
        }
    }
}
