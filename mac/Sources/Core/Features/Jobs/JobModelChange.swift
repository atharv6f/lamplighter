// The model picked on a job's page. The pick is sent at once, and the job's next
// run uses it. A job kept on this Mac so far is given a paid model only once the
// owner has read whom what it kept is sent to, and goes on.

import LinkRecords
import Observation

/// A paid model picked for a job that is kept on this Mac, until the owner
/// goes on or not.
public struct JobModelToConfirm: Sendable, Equatable {
    /// The model picked.
    public let choice: JobModelChoice
    /// Whom what the job kept is sent to.
    public let paid: PaidModel
}

/// The pick of a model on one job's page.
@MainActor @Observable public final class JobModelChange {
    /// Gives the job the model. None on the reader, which takes no act.
    public let set: ActControl<JobUseModelParams, JobUseModelReturns>?
    /// The pick that waits for the owner's yes to what it sends.
    public private(set) var asked: JobModelToConfirm?
    @ObservationIgnored private let job: JobId

    /// The act of the job, through the source's act runner.
    public init(job: JobId, acts: ActRunner?) {
        self.job = job
        set = acts?.control(for: Calls.jobUseModel)
    }

    /// The owner picked a model. `sentTo` is the paid model that would read what
    /// the job kept here, if there is one.
    public func pick(_ choice: JobModelChoice, sentTo paid: PaidModel?) async {
        asked = paid.map { JobModelToConfirm(choice: choice, paid: $0) }
        guard asked == nil else { return }
        await give(choice, sendOut: false)
    }

    /// The owner goes on with the paid model they were asked about.
    public func sendOut() async {
        guard let asked else { return }
        self.asked = nil
        await give(asked.choice, sendOut: true)
    }

    /// The owner keeps the model the job has.
    public func keep() { asked = nil }

    /// The owner left the page. Nothing more is sent by itself.
    public func leave() {
        asked = nil
        set?.leave()
    }

    private func give(_ choice: JobModelChoice, sendOut: Bool) async {
        // The main model is said by an empty text.
        await set?.press(
            JobUseModelParams(
                job: job, model: choice.own ?? "", sendOut: sendOut ? true : nil))
    }
}
