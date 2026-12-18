// Removing a job from its edit page: a press. Its past runs stay in the
// record. Once the service removed it, the page goes back to the jobs.

import LinkRecords
import Observation

/// The removal of one job.
@MainActor @Observable public final class JobRemoval {
    /// The act. None on the reader, which takes no act.
    public let removing: ActControl<JobRemoveParams, JobRemoveReturns>?
    @ObservationIgnored private let job: JobId
    @ObservationIgnored private let navigation: Navigation

    /// The removal of the job, through the source's act runner.
    public init(job: JobId, acts: ActRunner?, navigation: Navigation) {
        self.job = job
        self.navigation = navigation
        removing = acts?.control(for: Calls.jobRemove)
    }

    /// "Remove this job".
    public func remove() async {
        guard let removing else { return }
        await removing.press(JobRemoveParams(job: job))
        if removing.state == .done { navigation.openTop(.jobs) }
    }
}
