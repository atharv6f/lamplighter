// Deleting a job, and with it the page it keeps up to date when the owner says so.
// The page stays unless they turn that on: it may hold months of what the job
// gathered. Both can be brought back for 30 days, and come back together.

import LinkRecords
import Observation
import Words

/// The deletion of a job.
@MainActor @Observable public final class JobDeletion: Deletion {
    /// The job.
    public let thing: Deletable
    /// Its name.
    public let name: DeletableName?
    /// The act that deletes it.
    public let control: ActControl<JobRemoveParams, JobRemoveReturns>
    /// Nil: nothing has to be filled in first.
    public let notYet: AppWords? = nil
    /// Whether the page it keeps up to date goes too.
    public var withPage = false
    /// The job.
    public let job: JobId

    init(_ job: JobId, acts: ActRunner) {
        self.job = job
        thing = .job(job)
        name = .record(jobsName(job))
        control = acts.control(for: Calls.jobRemove)
    }

    /// The page, when it was to go too and couldn't.
    public var leftBehind: AppWords? {
        control.state == .done && control.result?.pageStays == true
            ? JobDeletionWords.pageStays : nil
    }

    /// The owner said yes. Returns once the act has its answer, or none.
    public func delete() async {
        await control.press(JobRemoveParams(job: job, withPage: withPage ? true : nil))
    }
}

/// The deletion of a job.
@MainActor public func deletion(ofJob job: JobId, acts: ActRunner) -> any Deletion {
    JobDeletion(job, acts: acts)
}

/// What the question says of the page a job keeps up to date.
public enum JobDeletionWords {
    /// The switch, by what the page is. Nil for a kind no job keeps.
    public static func also(_ type: ArtifactType) -> AppWords? {
        switch type {
        case .page: "Also delete its page"
        case .sheet: "Also delete its sheet"
        default: nil
        }
    }

    /// Under the switch for a page, which shows the rows of a sheet.
    public static let sheetStays: AppWords = "A separate sheet it shows stays in Artifacts."
    static let pageStays: AppWords =
        "The job is deleted. What it kept up to date couldn't be deleted, so it's still in Artifacts."
}
