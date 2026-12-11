// The trial copy: a service of its own with its own data, which the owner
// opens from the "Trial" entry and leaves with "Back to mine". It is a third
// source, and nothing it says reaches the owner's own store.

import LinkRecords
import Observation
import Ports

/// Where the trial copy is, for the shell to draw.
public enum TrialState: Sendable, Equatable {
    /// The owner's own shell is drawn.
    case off
    /// The trial copy is being started and linked.
    case opening
    /// The shell is drawn from the trial copy's source.
    case linked
    /// The trial copy could not be opened.
    case couldNotOpen(TrialProblem)
}

/// Why the trial copy could not be opened.
public enum TrialProblem: Sendable, Equatable {
    /// `trial_start` did not end well.
    case step(StepOutcome)
    /// Its result gave no socket path.
    case noSocket
    /// The socket's folder is not the owner's alone.
    case socketFolder(SocketFolderProblem)
    /// The socket did not open in time, or the service on it did not link as
    /// a trial copy.
    case notLinked
}

/// Opens and leaves the trial copy.
@MainActor @Observable public final class TrialKeeper {
    /// Where the trial copy is.
    public private(set) var state = TrialState.off
    /// The trial copy's source while it is open. Each opening makes a new
    /// one, and leaving drops it.
    public private(set) var source: Source?
    private let steps: StepRunner
    private let files: any FileFacts
    private let clock: any Clock
    private let makeSource: @MainActor () -> Source

    /// Makes the keeper. `makeSource` makes a source with the role `trial`
    /// each time the trial copy opens.
    public init(
        steps: StepRunner, files: any FileFacts, clock: any Clock,
        makeSource: @escaping @MainActor () -> Source
    ) {
        self.steps = steps
        self.files = files
        self.clock = clock
        self.makeSource = makeSource
    }

    /// The owner's press on "Trial": starts the trial copy and links to the
    /// socket its result gives.
    public func open() async {
        guard state != .opening, state != .linked else { return }
        state = .opening
        let outcome = await steps.run(.trialStart, from: .main)
        guard case .done(let fields) = outcome else {
            state = .couldNotOpen(.step(outcome))
            return
        }
        guard case .string(let socket) = fields["socket"] else {
            state = .couldNotOpen(.noSocket)
            return
        }
        if let problem = problem(withSocketFolderOf: socket, files: files) {
            state = .couldNotOpen(.socketFolder(problem))
            return
        }
        let source = makeSource()
        guard await connectOnceOpen(source, to: socket, clock: clock) else {
            state = .couldNotOpen(.notLinked)
            return
        }
        self.source = source
        state = .linked
        Task { await source.linked() }
    }

    /// The owner's "Back to mine": closes the link, stops the trial copy from
    /// its own shell, and drops its store.
    public func backToMine() async -> StepOutcome {
        await source?.client.close()
        source = nil
        state = .off
        return await steps.run(.trialStop, from: .trial)
    }
}
