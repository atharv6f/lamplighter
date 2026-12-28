// What a job's page can do: turn the job off, which takes power away and is a
// press; turn it back on, which gives it standing power again and always takes
// the stronger confirmation; and run it once now. Turning it on carries the
// mark of the job as the page drew it, so a job that changed since is not
// turned on unseen.

import LinkRecords
import Observation

/// The acts of one job's page. Each is none on the reader, which takes no
/// act.
@MainActor @Observable public final class JobControls {
    /// Turns the job off.
    public let pausing: ActControl<JobPauseParams, JobPauseReturns>?
    /// Turns it back on.
    public let resuming: ActControl<JobResumeParams, JobResumeReturns>?
    /// Runs it once now, beside its schedule.
    public let runningNow: ActControl<JobRunNowParams, JobRunNowReturns>?
    /// Whether the run that "Run now" asked for was seen at work.
    private var ranSincePressed = false
    @ObservationIgnored private let job: JobId

    /// The acts of the job, through the source's act runner.
    public init(job: JobId, acts: ActRunner?) {
        self.job = job
        pausing = acts?.control(for: Calls.jobPause)
        resuming = acts?.control(for: Calls.jobResume)
        runningNow = acts?.control(for: Calls.jobRunNow)
    }

    /// The owner flipped the switch. Off is a press. On sends the job's mark
    /// as drawn; `shownNow` gives the mark the page draws by the time the
    /// service asks for the confirmation, and a different one means the job
    /// changed under the owner's eyes.
    public func turn(on: Bool, shown: Hash, shownNow: @escaping @MainActor () -> Hash?) async {
        if on {
            await resuming?.press(
                JobResumeParams(job: job, jobHash: shown), stillAsShown: { shownNow() == shown })
        } else {
            await pausing?.press(JobPauseParams(job: job))
        }
    }

    /// "Run now".
    public func runNow() async {
        ranSincePressed = false
        await runningNow?.press(JobRunNowParams(job: job))
    }

    /// The service's status names a run of the job at work.
    public func runIsAtWork() {
        ranSincePressed = true
    }

    /// Whether the page says that a run is starting: from the press on "Run
    /// now" until its run is seen at work or, for one too short to be seen,
    /// until the job's times say how it went.
    public func isStarting(_ times: ReadState<PagedList<JobRunsReturns>>) -> Bool {
        guard !ranSincePressed, let runningNow else { return false }
        if runningNow.state == .sending { return true }
        guard runningNow.state == .done, let asked = runningNow.result?.occurrence.key else {
            return false
        }
        guard case .loaded(let list) = times else { return true }
        return !list.pages.flatMap(\.occurrences).contains {
            $0.key == asked && $0.state != .running
        }
    }
}
