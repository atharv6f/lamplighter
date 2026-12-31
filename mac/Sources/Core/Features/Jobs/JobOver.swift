// A job that says it is finished, on its page: what the owner said ends it, and
// the two answers. A run can't end its own job, so the owner does.

import LinkRecords
import Observation
import Words

/// The answers to a job that says it is finished.
@MainActor @Observable public final class JobOverActs {
    /// Ends the job.
    public let ending: ActControl<JobEndParams, JobEndReturns>?
    /// Has it go on, and never ask for the same reason again.
    public let keeping: ActControl<JobKeepOnParams, JobKeepOnReturns>?
    @ObservationIgnored private let job: JobId

    /// The answers for one job, through the act runner of the source that drew
    /// the page. The reader has none.
    public init(job: JobId, acts: ActRunner?) {
        self.job = job
        ending = acts?.control(for: Calls.jobEnd)
        keeping = acts?.control(for: Calls.jobKeepOn)
    }

    /// The owner ends the job.
    public func end() async {
        await ending?.press(JobEndParams(job: job))
    }

    /// The owner keeps it going, though what the card says ends it has come. The
    /// service refuses when other words end it by now.
    public func keepGoing(past words: String) async {
        await keeping?.press(JobKeepOnParams(job: job, words: words))
    }

    /// The card left the page.
    public func closed() {
        ending?.leave()
        keeping?.leave()
    }
}

/// The words of that card.
public enum JobOverWords {
    /// Its question.
    public static let isItFinished: AppWords = "Is this job finished?"
    /// Ends the job.
    public static let endIt: AppWords = "End it"
    /// Has it go on.
    public static let keepItGoing: AppWords = "Keep it going"

    /// What the owner said ends it, in their own words.
    public static func because(_ words: String) -> JobsLine {
        JobsLine([
            .words("You said what ends it: “"), .record(RecordText(words)), .words("”."),
        ])
    }
}
