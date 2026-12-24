// A change to a job that was drafted and not saved. The service keeps it, so
// it waits on the job until the owner saves it or throws it away, however
// they left the page it was made on.

import LinkRecords

extension JobDraft {
    /// Whether the draft is a change that leaves the job's check as it is, so
    /// there is no check to read before it is saved.
    public var keepsItsCheck: Bool {
        replaces != nil && checkText == nil && !changed.contains("check")
    }
}

/// The newest change to the job that waits to be saved, from the jobs' read,
/// whose drafts come oldest first. A new job of the same name is no change.
public func jobsChangeWaiting(on job: JobId, in jobs: ReadState<JobListReturns>) -> JobDraft? {
    guard case .loaded(let answer) = jobs else { return nil }
    return answer.drafts.last { $0.replaces != nil && $0.job.id == job }
}
