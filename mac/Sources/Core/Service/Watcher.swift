// The watcher holds the one value every screen reads for the main source:
// the service's state, one of eleven. It connects, tries again a little
// later each time, asks launchd through `service_state` only while the
// socket does not open, and says when the app cannot talk to the service.

import LinkRecords
import Observation
import Ports

/// The service's state, as every screen reads it.
public enum WatcherState: Sendable, Equatable {
    /// The command fails its check, or Lamplighter has never run here.
    case notSetUp(NotSetUp)
    /// A first try is under way, with nothing held.
    case connecting
    /// The socket does not open and launchd runs the process.
    case starting
    /// The socket does not open, launchd runs no process, and the service
    /// was last alive at this time.
    case notRunning(since: Time)
    /// A link dropped, and the store still holds what was shown.
    case reconnecting
    /// Linked, and the stream has not caught up.
    case catchingUp
    /// Linked, and the service reads the runs a kill left open.
    case reading
    /// Linked, and the service is up and doing work.
    case serving
    /// Linked, and the service takes messages and runs nothing.
    case safeMode
    /// Linked, and the status holds a value this app does not know.
    case notKnown(ServiceState)
    /// The app cannot talk to this Lamplighter.
    case cannotTalk(CannotTalk)
}

extension WatcherState {
    /// Whether the service is on its way, so a read that failed is sent again
    /// by itself soon.
    var isOnItsWay: Bool {
        switch self {
        case .connecting, .starting, .reconnecting, .catchingUp, .reading: true
        case .notSetUp, .notRunning, .serving, .safeMode, .notKnown, .cannotTalk: false
        }
    }

    /// Whether the watcher found Lamplighter set up here. On its first try it
    /// does not know yet.
    var isSetUp: Bool {
        switch self {
        case .connecting, .notSetUp: false
        case .starting, .notRunning, .reconnecting, .catchingUp, .reading, .serving, .safeMode,
            .notKnown, .cannotTalk:
            true
        }
    }
}

/// Why the state is "Not set up".
public enum NotSetUp: Sendable, Equatable {
    /// The checkout's command fails its check.
    case command(PathProblem)
    /// launchd runs no process and there is no heartbeat time.
    case neverRan
}

/// Why the app cannot talk to this Lamplighter.
public enum CannotTalk: Sendable, Equatable {
    /// The service speaks no version of the link this app does, and says so.
    case versionNotSpoken(MarkedText)
    /// The service gave another role than the main source's.
    case wrongRole(LinkRole)
    /// Three hellos in a row got no answer.
    case noAnswers
    /// Lines that could not be read kept coming after the stream started again
    /// from now.
    case unreadable
    /// The socket's folder is not the owner's alone.
    case socketFolder(SocketFolderProblem)
}

extension WatcherState {
    /// The state of a source that is linked, from its store: catching up
    /// until the stream has caught up, then what the status says. A lost
    /// connection clears the store's mark, so it reads as catching up again.
    @MainActor public static func linkedState(of store: Store) -> WatcherState {
        guard store.caughtUp, let status = store.status else { return .catchingUp }
        switch status.state {
        case .reading: return .reading
        case .serving: return .serving
        case .safeMode: return .safeMode
        default: return .notKnown(status.state)
        }
    }
}

/// Where the watcher is, with the link's own state left to the store.
private enum Phase: Equatable {
    case notSetUp(NotSetUp)
    case connecting
    case starting
    case notRunning(since: Time)
    case reconnecting
    case linked
    case cannotTalk(CannotTalk)
}

/// Watches the main source's service for the app's whole run.
@MainActor @Observable public final class Watcher {
    private let source: Source
    private let steps: StepRunner
    private let files: any FileFacts
    private let clock: any Clock
    private let socketPath: String
    private let reader: ReaderKeeper
    /// The reader runs while the state is "Not running", and only then.
    private var phase = Phase.connecting {
        didSet {
            switch (oldValue, phase) {
            case (.notRunning, .notRunning): break
            case (_, .notRunning) where !readerStaysOut: changeReader { $0.start() }
            case (.notRunning, _): changeReader { await $0.stop() }
            default: break
            }
        }
    }
    /// Whether the reader may not start, since it holds the store.
    private var readerStaysOut = false
    /// The last change to the reader, so each waits for the one before.
    private var readerChange: Task<Void, Never>?
    /// How a failed `service_state` ended, shown under the band while the
    /// watcher cannot tell starting from not running. Nil once it worked.
    public private(set) var stateStepFailure: StepOutcome?
    /// Tries that failed in a row, for the wait before the next.
    private var failedTries = 0
    /// Hellos in a row that got no answer.
    private var unansweredHellos = 0
    /// When `service_state` was last asked, on the clock's count.
    private var lastStateAsk: Double?
    /// When the set-up installed the service, on the clock's count.
    private var installedAt: Double?
    /// Whether the Mac went to sleep since the link was last made new.
    private var slept = false
    private var wakeUp: CheckedContinuation<Void, Never>?
    private var timer: Task<Void, Never>?

    /// Makes the watcher of the main source, with the socket's path and the
    /// keeper of the reader it starts while the service is not running.
    public init(
        source: Source, steps: StepRunner, files: any FileFacts, clock: any Clock,
        socketPath: String, reader: ReaderKeeper
    ) {
        self.source = source
        self.reader = reader
        self.steps = steps
        self.files = files
        self.clock = clock
        self.socketPath = socketPath
    }

    /// The state every screen reads. Inside a link it is what the store's
    /// status says once the stream caught up.
    public var state: WatcherState {
        switch phase {
        case .notSetUp(let why): .notSetUp(why)
        case .connecting: .connecting
        case .starting: .starting
        case .notRunning(let since): .notRunning(since: since)
        case .reconnecting: .reconnecting
        case .cannotTalk(let why): .cannotTalk(why)
        case .linked: linkedState
        }
    }

    private var linkedState: WatcherState {
        .linkedState(of: source.store)
    }

    /// Runs until its task is cancelled. "Not set up" is never remembered:
    /// it is worked out again at each start.
    public func run() async {
        phase = startingPhase()
        while !Task.isCancelled {
            await step()
        }
    }

    /// Ends a wait at once: the owner's "Try again" while the app cannot talk
    /// to the service, or a press that started it.
    public func tryAgain() {
        timer?.cancel()
        timer = nil
        wakeUp?.resume()
        wakeUp = nil
    }

    /// The Mac goes to sleep or woke. Before sleep the stream closes, so the
    /// service lets go of it. After waking the connection closes too, since
    /// one that slept may not be the one the service still holds, and the
    /// watcher connects again at once from the store's place.
    public func macEvent(_ event: MacEvent) {
        switch event {
        case .willSleep:
            slept = true
            Task { [source] in await source.client.stopWatching() }
        case .woke where slept:
            slept = false
            Task { [source] in await source.client.close() }
            tryAgain()
        default:
            return
        }
    }

    /// The set-up screens are done. The watcher checks the command again and
    /// connects.
    public func setUpDone() {
        guard case .notSetUp = phase else { return }
        installedAt = clock.elapsed()
        // What launchd said before the install no longer holds.
        lastStateAsk = nil
        tryAgain()
    }

    /// Stops the reader, and starts none until `letReaderIn`. Returns once it has
    /// let go of the store.
    func keepReaderOut() async {
        readerStaysOut = true
        changeReader { await $0.stop() }
        await readerChange?.value
    }

    /// The reader may run again while the service does not.
    func letReaderIn() {
        readerStaysOut = false
        if case .notRunning = phase { changeReader { $0.start() } }
    }

    private func changeReader(_ change: @escaping @MainActor (ReaderKeeper) async -> Void) {
        let previous = readerChange
        let reader = reader
        readerChange = Task {
            await previous?.value
            await change(reader)
        }
    }

    private func startingPhase() -> Phase {
        if let problem = steps.commandProblem() {
            return .notSetUp(.command(problem))
        }
        return .connecting
    }

    private func step() async {
        switch phase {
        case .notSetUp:
            await pause(nil)
            phase = startingPhase()
        case .cannotTalk:
            await pause(Limits.cannotTalkRetrySeconds)
            unansweredHellos = 0
            failedTries = 0
            phase = .connecting
        case .linked:
            await stayLinked()
        case .connecting, .reconnecting, .starting, .notRunning:
            await tryToConnect()
        }
    }

    private func tryToConnect() async {
        if let problem = problem(withSocketFolderOf: socketPath, files: files) {
            phase = .cannotTalk(.socketFolder(problem))
            return
        }
        switch await source.client.connect(path: socketPath) {
        case .linked, .alreadyConnected:
            linked()
        case .notOpened:
            await socketDidNotOpen()
        case .noAnswer:
            unansweredHellos += 1
            if unansweredHellos >= Limits.unansweredHellos {
                phase = .cannotTalk(.noAnswers)
            } else {
                await waitBeforeNextTry()
            }
        case .versionNotSpoken(let message):
            phase = .cannotTalk(.versionNotSpoken(message))
        case .wrongRole(let role):
            phase = .cannotTalk(.wrongRole(role))
        case .breach:
            await afterBreach()
        }
    }

    private func linked() {
        phase = .linked
        failedTries = 0
        unansweredHellos = 0
        stateStepFailure = nil
        // A drop starts a new outage, in which launchd is asked at once.
        lastStateAsk = nil
        // The reads are not waited for: a drop while they are on their way
        // must reach the watcher at once.
        Task { await source.linked() }
    }

    /// Holds the link until it drops. The screens keep what the store holds,
    /// under the band, and controls for acts are disabled at once.
    private func stayLinked() async {
        _ = await source.client.waitForEnd()
        phase = .reconnecting
        if source.client.breachesInARow >= 2 * Limits.breachesInARow {
            phase = .cannotTalk(.unreadable)
        }
    }

    /// The client starts the stream from now after three breaches in a row.
    /// Three more mean that did not help.
    private func afterBreach() async {
        if source.client.breachesInARow >= 2 * Limits.breachesInARow {
            phase = .cannotTalk(.unreadable)
        } else {
            await waitBeforeNextTry()
        }
    }

    /// Asks launchd what runs, at most every two seconds, then waits before
    /// the next try.
    private func socketDidNotOpen() async {
        let now = clock.elapsed()
        if lastStateAsk.map({ now - $0 >= Limits.serviceStateEverySeconds }) ?? true {
            lastStateAsk = now
            await askServiceState()
        }
        if case .notSetUp = phase { return }
        await waitBeforeNextTry()
    }

    private func askServiceState() async {
        let outcome = await steps.run(.serviceState, from: .main)
        switch outcome {
        case .done(let fields):
            guard let result = ServiceStateResult(fields) else {
                stateStepFailure = .failed(
                    StepFailure(
                        reason: StepReason.badOutput, message: nil, ending: .exited(code: 0)))
                return
            }
            stateStepFailure = nil
            phase = phase(from: result)
        case .notRun(.unsafeCommand(let problem)):
            phase = .notSetUp(.command(problem))
        case .failed, .notRun:
            // Starting cannot be told from not running: the watcher stays
            // where it is and keeps trying the socket.
            stateStepFailure = outcome
        }
    }

    private func phase(from result: ServiceStateResult) -> Phase {
        if result.running { return .starting }
        guard let lastAlive = result.lastAlive else {
            // Just installed, it may not run yet.
            let isStarting =
                installedAt.map { clock.elapsed() - $0 < Limits.firstStartSeconds } ?? false
            return isStarting ? .starting : .notSetUp(.neverRan)
        }
        return .notRunning(since: lastAlive)
    }

    /// Waits 0.25 s after the first failed try, twice as long after each
    /// next one, and never more than 5 s.
    private func waitBeforeNextTry() async {
        let doubled = Limits.firstRetrySeconds * Double(1 << min(failedTries, 16))
        failedTries += 1
        await pause(min(doubled, Limits.longestRetrySeconds))
    }

    /// Waits the seconds, or until `tryAgain`, or until then when no time is
    /// given. Cancelling the watcher's task ends the wait too.
    private func pause(_ seconds: Double?) async {
        await withTaskCancellationHandler {
            await withCheckedContinuation { continuation in
                guard !Task.isCancelled else {
                    continuation.resume()
                    return
                }
                wakeUp = continuation
                guard let seconds else { return }
                let clock = clock
                timer = Task { [weak self] in
                    if await clock.wait(seconds: seconds) {
                        self?.tryAgain()
                    }
                }
            }
        } onCancel: {
            Task { @MainActor [weak self] in self?.tryAgain() }
        }
    }
}
