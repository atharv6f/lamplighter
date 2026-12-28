// The owner's answers to a job that asked for an app, beside connecting it: let
// the job use an account that is connected already, or have it go on without.

import LinkRecords
import Observation

/// The presses of a job's card that names an app.
@MainActor @Observable public final class JobAppActs {
    /// Gives the job a connected account, which asks for the strong yes.
    public let useAccount: ActControl<JobUseAccountParams, JobUseAccountReturns>?
    /// Has the job do the rest without the app from now on.
    public let goWithout: ActControl<JobGoWithoutParams, JobGoWithoutReturns>?
    @ObservationIgnored private let job: JobId

    /// The presses on one job, through the act runner of the source that drew
    /// the page. The reader has none.
    public init(job: JobId, acts: ActRunner?) {
        self.job = job
        useAccount = acts?.control(for: Calls.jobUseAccount)
        goWithout = acts?.control(for: Calls.jobGoWithout)
    }

    /// The owner lets the job use this account.
    public func use(_ server: String) async {
        await useAccount?.press(JobUseAccountParams(job: job, server: server))
    }

    /// The owner has the job go on without the app.
    public func goOnWithout(_ app: AppNeeded) async {
        await goWithout?.press(JobGoWithoutParams(job: job, service: app.service))
    }

    /// The card left the page: each act's answer is let go.
    public func closed() {
        useAccount?.leave()
        goWithout?.leave()
    }
}
