// What a job's page can do: turn the job off, which takes power away and is a
// press; turn it back on, which gives it standing power again and always takes
// the stronger confirmation; and run it once now. It can also end the job, which a
// press undoes for one that runs again and again. Turning it on carries the mark of
// the job as the page drew it, so a job that changed since is not turned on unseen.
// Undoing its last change carries that mark too. The page also tells the service
// that the owner has seen the result it shows. For the newest that takes "New" from
// the job's card.

import LinkRecords
import Observation
import Words

/// The acts of one job's page. Each is none on the reader, which takes no
/// act.
@MainActor @Observable public final class JobControls {
    /// Turns the job off.
    public let pausing: ActControl<JobPauseParams, JobPauseReturns>?
    /// Turns it back on.
    public let resuming: ActControl<JobResumeParams, JobResumeReturns>?
    /// Ends it.
    public let ending: ActControl<JobEndParams, JobEndReturns>?
    /// Runs it once now, beside its schedule.
    public let runningNow: ActControl<JobRunNowParams, JobRunNowReturns>?
    /// Puts it back as it was before its last change.
    public let puttingBack: ActControl<JobPutBackParams, JobPutBackReturns>?
    /// Says that a result was seen.
    private let seeing: ActControl<RunMarkSeenParams, RunMarkSeenReturns>?
    /// The run last said to be seen, so that it is said once.
    @ObservationIgnored private var seen: RunId?
    /// Whether the run that "Run now" asked for was seen at work.
    private var ranSincePressed = false
    @ObservationIgnored private let job: JobId

    /// The acts of the job, through the source's act runner.
    public init(job: JobId, acts: ActRunner?) {
        self.job = job
        pausing = acts?.control(for: Calls.jobPause)
        resuming = acts?.control(for: Calls.jobResume)
        ending = acts?.control(for: Calls.jobEnd)
        runningNow = acts?.control(for: Calls.jobRunNow)
        puttingBack = acts?.control(for: Calls.jobPutBack)
        seeing = acts?.control(for: Calls.runMarkSeen)
    }

    /// The page shows this result, which was news. One that could not be said
    /// is said again the next time the page opens, so nothing is shown of it.
    public func saw(_ run: RunId) async {
        guard seen != run else { return }
        seen = run
        await seeing?.press(RunMarkSeenParams(runs: [run]))
    }

    /// The owner left the page. Nothing more is sent by itself.
    public func leave() {
        resuming?.leave()
        pausing?.leave()
        ending?.leave()
        runningNow?.leave()
        puttingBack?.leave()
        seeing?.leave()
    }

    /// The owner paused the job, or lets it go on. Off is a press. On sends the job's mark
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

    /// "End". Its runs and all it made stay.
    public func end() async {
        await ending?.press(JobEndParams(job: job))
    }

    /// "Undo the last change". The service answers with what comes back, and the
    /// owner confirms that. `shownNow` is as above.
    public func putBack(shown: Hash, shownNow: @escaping @MainActor () -> Hash?) async {
        await puttingBack?.press(
            JobPutBackParams(job: job, jobHash: shown), stillAsShown: { shownNow() == shown })
    }

    /// The job is another one now, so no card about the one before it stays.
    public func jobChanged() {
        resuming?.recordChanged()
        puttingBack?.recordChanged()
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

    /// What the page says of a run that is starting. While everything is paused the
    /// service keeps it until the owner lets all go on.
    public static func startingWords(_ status: Status?) -> AppWords {
        status?.pausedSince == nil ? JobsWords.starting : JobsWords.startsOnceResumed
    }
}
