// A job's name, as each page says it.

import LinkRecords
import Words

/// The name the owner gave the job, or for one with none its id in words:
/// "Inbox digest".
public func jobsName(_ job: Job) -> RecordText {
    job.name.map { RecordText($0) } ?? jobsName(job.id)
}

/// A job's name in words, from the id it was set up under, for a page that
/// holds no more of the job than its id.
public func jobsName(_ job: JobId) -> RecordText {
    RecordText(ToolNames.readable(job.rawValue))
}
