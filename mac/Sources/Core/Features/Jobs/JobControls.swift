// What a job's page can do: turn the job off, which takes power away and is a
// press; turn it back on, which gives it standing power again and always takes
// the stronger confirmation; and run it once now. Turning it on carries the
// mark of the job as the page drew it, so a job that changed since is not
// turned on unseen.

import LinkRecords

/// The acts of one job's page. Each is none on the reader, which takes no
/// act.
@MainActor public final class JobControls {
    /// Turns the job off.
    public let pausing: ActControl<JobPauseParams, JobPauseReturns>?
    /// Turns it back on.
    public let resuming: ActControl<JobResumeParams, JobResumeReturns>?
    /// Runs it once now, beside its schedule.
    public let runningNow: ActControl<JobRunNowParams, JobRunNowReturns>?
    private let job: JobId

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
        await runningNow?.press(JobRunNowParams(job: job))
    }
}
