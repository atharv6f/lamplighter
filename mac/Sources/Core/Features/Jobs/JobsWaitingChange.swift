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

    /// Whether the job would have no check of its own, so there is none to
    /// read: its repository's tests judge it, the owner wants none, or no fair
    /// one could be drafted.
    public var hasNoCheckOfItsOwn: Bool {
        checkText == nil && !keepsItsCheck && (job.repo != nil || job.check == builtInCheck)
    }
}

/// The newest change to the job that can be saved, from the jobs' read, whose
/// drafts come oldest first.
public func jobsChangeWaiting(on job: JobId, in jobs: ReadState<JobListReturns>) -> JobDraft? {
    guard case .loaded(let answer) = jobs else { return nil }
    return answer.drafts.last { $0.job.id == job && jobsCanSaveChange($0, to: answer.jobs) }
}

/// Whether the draft changes one of the jobs as it is now. The service saves
/// no change of a job that was changed again since, or removed.
func jobsCanSaveChange(_ draft: JobDraft, to jobs: [Job]) -> Bool {
    jobs.contains { $0.id == draft.job.id && $0.jobHash == draft.replaces }
}
