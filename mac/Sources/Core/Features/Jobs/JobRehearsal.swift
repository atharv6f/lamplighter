// Rehearsing a job: the service runs it once with every change and every
// outward action, outward reads too, refused, and says what it would have
// done. It uses a model, so it starts only at the owner's press, and it is
// long work: the page follows the operation in the store until it ends with
// the rehearsal.

import Foundation
import LinkRecords
import Observation
import Words

/// Where a rehearsal stands.
public enum JobRehearsalStage: Sendable, Equatable {
    /// None was started on this page.
    case idle
    /// The service is rehearsing it, as the long work says.
    case rehearsing(LinkOperation)
    /// It ended with what the rehearsal showed.
    case rehearsed(Rehearsal)
    /// It failed, with the service's reason.
    case failed(ErrorData?)
}

/// One job's rehearsal.
@MainActor @Observable public final class JobRehearsing {
    /// The act that starts it. None on the reader, which takes no act.
    public let rehearsing: ActControl<JobRehearseParams, JobRehearseReturns>?
    @ObservationIgnored private let job: JobId
    @ObservationIgnored private let store: Store
    /// The long work of the rehearsal, as its act gave it.
    private var started: LinkOperation?

    /// The rehearsal of the job, through the source's store and act runner.
    public init(job: JobId, store: Store, acts: ActRunner?) {
        self.job = job
        self.store = store
        rehearsing = acts?.control(for: Calls.jobRehearse)
    }

    /// Where it stands: the long work as the store now has it, which the
    /// stream keeps up to date, or as the act gave it until then.
    public var stage: JobRehearsalStage {
        guard let started else { return .idle }
        let work = store.operations[started.id] ?? started
        switch work.state {
        case .done:
            guard let rehearsal = jobsResult(of: work, as: Rehearsal.self) else {
                return .failed(nil)
            }
            return .rehearsed(rehearsal)
        case .failed: return .failed(work.failure)
        default: return .rehearsing(work)
        }
    }

    /// Follows a rehearsal already in the store, such as the one a window
    /// was opened at.
    public func follow(_ operation: OperationId) {
        guard started == nil, let work = store.operations[operation] else { return }
        started = work
    }

    /// "Rehearse it": a press. One that is going on is not started again.
    public func rehearse() async {
        guard let rehearsing, !isRehearsing else { return }
        await rehearsing.press(JobRehearseParams(job: job))
        if let operation = rehearsing.result?.operation { started = operation }
    }

    private var isRehearsing: Bool {
        if case .rehearsing = stage { return true }
        return false
    }
}

/// What the page draws of a rehearsal that ended.
public struct JobRehearsalFacts: Sendable, Equatable {
    /// What it would have done in the world, each refused.
    public let refused: AppWords
    /// Said when the job needs the web or an account, which a rehearsal
    /// cannot reach.
    public let sawNothing: AppWords?
    /// "Used 9 steps and 48 seconds, and no money".
    public let used: AppWords?
    /// The run's own line: what it would have replied.
    public let line: MarkedText?
}

/// The facts of a rehearsal that ended.
public func jobRehearsalFacts(_ rehearsal: Rehearsal) -> JobRehearsalFacts {
    let refused: AppWords =
        switch rehearsal.refused {
        case 0: "It would have changed nothing and sent nothing."
        case 1: "It would have made 1 change or outward action, and it was refused."
        default:
            "It would have made " + countWords(rehearsal.refused)
                + " changes or outward actions, and each was refused."
        }
    return JobRehearsalFacts(
        refused: refused,
        sawNothing: rehearsal.sawNothing
            ? "This job needs the web or an account, which a rehearsal cannot reach, so it saw"
                + " nothing there. A run for real may do more than this." : nil,
        used: jobRehearsalUsed(rehearsal.run), line: rehearsal.run.detail)
}

private func jobRehearsalUsed(_ run: Run) -> AppWords? {
    guard let totals = run.totals else { return nil }
    var used: AppWords =
        "Used " + countWords(totals.steps) + (totals.steps == 1 ? " step" : " steps")
    if let ended = run.endedAt {
        let seconds = Int(ended.date.timeIntervalSince(run.startedAt.date).rounded())
        used = used + " and " + jobsTook(seconds: max(seconds, 0))
    }
    switch totals.cost {
    case nil: return used + ", with no price"
    case 0: return used + ", and no money"
    case let cost: return used + ", and " + moneyWords(cost)
    }
}
