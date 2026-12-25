// The forms of jobs whose check was still being drafted when the owner left
// the page, or could not be drafted. The page says that they can leave, so
// the form is kept here with what they typed until its draft is ready, which
// the service then lists itself. Kept while the app is open, not after.

import Foundation
import LinkRecords
import Observation
import Words

/// The forms kept after their page was left, one set for each source.
@MainActor @Observable public final class JobsFormsLeft {
    private var kept: [JobsFormFlow] = []

    /// No forms yet.
    public init() {}

    /// The page of the form was left. The form is kept only while its check
    /// is being drafted, or could not be: one never sent is the owner's to
    /// drop, and a finished draft is in the service's own list.
    public func pageLeft(_ flow: JobsFormFlow) {
        kept.removeAll { $0 === flow || $0.waitingRow == nil }
        if flow.waitingRow != nil { kept.append(flow) }
    }

    /// The form whose long work has this id, as the jobs' row names it.
    public func form(drafting work: String?) -> JobsFormFlow? {
        guard let work else { return nil }
        return kept.first { $0.waitingRow?.draft == work }
    }

    /// The form of a change to the job, the newest one left.
    public func form(changing job: JobId) -> JobsFormFlow? {
        kept.last { $0.editing?.id == job && $0.waitingRow != nil }
    }

    /// The rows the jobs show for the forms kept, oldest first.
    public var rows: [JobsDraftRow] { kept.compactMap(\.waitingRow) }
}

extension JobsFormFlow {
    /// The jobs' row of a form whose check is being drafted or could not be,
    /// or nil at any other stage. It goes by the id of the long work, as
    /// there is no draft yet.
    var waitingRow: JobsDraftRow? {
        guard let work = longWork else { return nil }
        let words: AppWords
        switch stage {
        case .drafting: words = "Not saved: its check is being drafted"
        case .draftFailed: words = "Not saved: its check couldn't be drafted"
        case .filling, .review: return nil
        }
        return JobsDraftRow(
            draft: work.rawValue,
            opens: editing.map { .jobEdit($0.id) } ?? .jobForm(draft: work.rawValue),
            name: editing.map { jobsName($0.id) } ?? RecordText(values.name), words: words,
            isHeld: false)
    }
}
