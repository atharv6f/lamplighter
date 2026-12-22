// The model on this Mac, downloaded from the set-up. Nothing downloads until
// the owner says so: the screen first reads the download's plan, which names
// the model, its size and where it comes from, and the download starts only
// at "Download it". A plan that takes more than a few seconds is said to be
// slow, and one that could not be read can be read again. While the download
// runs the screen shows how much has come, and "Stop" ends it.

import LinkRecords
import Observation
import Ports

/// After this many seconds of reading the plan, the screen says it is slow.
private let planSlowAfterSeconds = 5.0

/// What the download would fetch, as its plan gave it.
public struct ModelPlan: Sendable, Equatable {
    /// The model's name, which the download takes.
    public let name: String
    /// Its size, in bytes.
    public let sizeBytes: Int
    /// Where it comes from: the repository the settings name. The app did
    /// not write it.
    public let source: String

    /// The plan a plan step's result gives, or none when a field is missing.
    public init?(_ result: [String: Json]) {
        guard case .string(let name) = result["name"],
            case .int(let size) = result["bytes"],
            case .string(let source) = result["repo"]
        else { return nil }
        self.name = name
        sizeBytes = size
        self.source = source
    }
}

/// The download of the model on this Mac, as the set-up runs it.
@MainActor @Observable public final class WeightsDownload {
    /// The plan, once read.
    public private(set) var plan: ModelPlan?
    /// Whether the plan is being read now.
    public private(set) var readingPlan = false
    /// Whether the plan has been read for more than a few seconds, so the
    /// screen says it can take a while.
    public private(set) var planSlow = false
    /// While the download runs, the part of it done, from 0 to 1.
    public private(set) var part: Double?
    /// The last plan or download that did not end well, for the screen to
    /// say so. A download the owner stopped is no failure.
    public private(set) var failure: StepOutcome?
    @ObservationIgnored private let steps: StepRunner
    @ObservationIgnored private let clock: any Clock
    @ObservationIgnored private var running: LongStep?
    /// Whether a download is on its way to starting. It is set before the
    /// step is started, since the start waits on the step runner and a
    /// second press in that wait would start a second download.
    @ObservationIgnored private var starting = false
    @ObservationIgnored private var stoppedByOwner = false

    /// The download of the set-up with this step runner, and the clock that
    /// says when the plan is slow.
    public init(steps: StepRunner, clock: any Clock) {
        self.steps = steps
        self.clock = clock
    }

    /// Whether the download runs now.
    public var downloading: Bool { part != nil }

    /// Whether the plan could not be read, so the screen offers to read it
    /// again.
    public var planFailed: Bool { plan == nil && !readingPlan && failure != nil }

    /// Reads the plan, when the screen comes up and again after it could not
    /// be read. Once read it is kept.
    public func readPlan() async {
        guard plan == nil, !readingPlan else { return }
        readingPlan = true
        failure = nil
        let slow = Task { [weak self, clock] in
            guard await clock.wait(seconds: planSlowAfterSeconds) else { return }
            self?.planSlow = true
        }
        defer {
            slow.cancel()
            readingPlan = false
            planSlow = false
        }
        let outcome = await steps.run(.modelPlan, from: .setUp)
        guard case .done(let result) = outcome else {
            failure = outcome
            return
        }
        guard let read = ModelPlan(result) else {
            failure = .failed(
                StepFailure(reason: StepReason.badOutput, message: nil, ending: .exited(code: 0)))
            return
        }
        failure = nil
        plan = read
    }

    /// "Download it": downloads the model the plan named, and says whether
    /// it ended well. Stopped by the owner, it did not.
    public func download() async -> Bool {
        guard let plan, running == nil, !starting else { return false }
        starting = true
        failure = nil
        let arguments = [StepArgument.name(plan.name, from: [plan.name])]
        let start = await steps.start(.modelDownload, arguments, from: .setUp)
        starting = false
        switch start {
        case .notRun(let refusal):
            failure = .notRun(refusal)
            return false
        case .running(let step):
            return await follow(step, of: plan)
        }
    }

    /// "Stop": ends the download and every program it started.
    public func stop() async {
        guard let running else { return }
        stoppedByOwner = true
        await running.stop()
    }

    /// Follows the download to its end, showing how much came.
    private func follow(_ step: LongStep, of plan: ModelPlan) async -> Bool {
        running = step
        part = 0
        defer {
            running = nil
            part = nil
            stoppedByOwner = false
        }
        let outcome = await step.untilEnded { [weak self] line in
            self?.took(line, of: plan)
        }
        if case .done = outcome { return true }
        if !stoppedByOwner { failure = outcome }
        return false
    }

    /// A progress line says how many bytes of the whole download have come
    /// so far, and of how many. A line for one file alone also carries the
    /// whole, so it is read from there.
    private func took(_ line: [String: Json], of plan: ModelPlan) {
        guard case .object(let progress) = line["progress"],
            case .int(let done) = progress["all_done_bytes"],
            case .int(let all) = progress["all_bytes"], all > 0
        else { return }
        part = min(1, Double(done) / Double(all))
    }
}
