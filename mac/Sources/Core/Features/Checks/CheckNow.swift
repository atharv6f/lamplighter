// How a check stands now: on, paused, over, or waiting to hear whether it is
// over. A press on its row in the chat, or in the list on the page of jobs, turns
// it off and on.

import Foundation
import LinkRecords
import Observation
import Words

/// Whether a check looks.
public enum CheckPower: Sendable, Equatable {
    case on
    /// It is paused, perhaps to a day: "Paused until Monday".
    case paused(AppWords)
    /// It has ended.
    case ended

    /// Whether the check looks.
    public var isOn: Bool { self == .on }
}

/// Whether the job, a check, looks now.
public func checkPower(_ job: Job, now: Date, zone: DrawingZone) -> CheckPower {
    if jobIsOver(job, now: now, zone: zone) { return .ended }
    return job.enabled ? .on : .paused(jobPaused(job, now: now, zone: zone))
}

/// The checks of a chat that look finished, to ask about at its end: each whose own
/// row has more of the chat under it.
public func checksToAskAbout(
    _ rows: [ChatRow], in list: ReadState<JobListReturns>, now: Date, zone: DrawingZone
) -> [JobId] {
    guard case .loaded(let answer) = list else { return [] }
    return rows.compactMap { row in
        guard case .keptCheck(let kept) = row, !kept.isLast,
            let job = answer.jobs.first(where: { $0.id == kept.job }), job.watch?.over != nil,
            checkPower(job, now: now, zone: zone) != .ended
        else { return nil }
        return kept.job
    }
}

/// The presses on one check.
@MainActor @Observable public final class CheckActs {
    /// Stops it for now.
    public let pausing: ActControl<JobPauseParams, JobPauseReturns>?
    /// Has it look again. A check only reads and tells, so this is a press.
    public let resuming: ActControl<JobWatchAgainParams, JobWatchAgainReturns>?
    /// Ends it, or keeps it going, once what ends it has come.
    public let over: JobOverActs
    @ObservationIgnored private let job: JobId

    /// The presses on the check. The reader, which has no `acts`, takes none.
    public init(job: JobId, acts: ActRunner?) {
        self.job = job
        pausing = acts?.control(for: Calls.jobPause)
        resuming = acts?.control(for: Calls.jobWatchAgain)
        over = JobOverActs(job: job, acts: acts)
    }

    /// Whether a press is taken now: one at a time, and none on the reader.
    public var takesPress: Bool {
        [
            pausing?.state.isAtAnEnd, resuming?.state.isAtAnEnd, over.ending?.state.isAtAnEnd,
            over.keeping?.state.isAtAnEnd,
        ].allSatisfy { $0 == true }
    }

    /// The owner stops it, or has it look again.
    public func turn(on: Bool) async {
        if on {
            await resuming?.press(JobWatchAgainParams(job: job))
        } else {
            await pausing?.press(JobPauseParams(job: job))
        }
    }

    /// The row left the page.
    public func leave() {
        pausing?.leave()
        resuming?.leave()
        over.closed()
    }
}
