// The forms of jobs the owner left with something in them the service does not
// have. While a check is being drafted, or could not be, the page says that
// they can leave, so the form is kept here with what they typed until its
// draft is ready, which the service then lists itself. A form that was not
// sent is kept too, as a chat keeps the message typed in it: a new job's for
// the next "New job", and a change for the next "Edit" of its job. Kept while
// the app is open, not after.

import Foundation
import LinkRecords
import Observation
import Words

/// The forms kept after their page was left, one set for each source.
@MainActor @Observable public final class JobsFormsLeft {
    private var kept: [JobsFormFlow] = []

    /// No forms yet.
    public init() {}

    /// The page of the form was left. The form is kept while its check is
    /// being drafted, or could not be, and while it holds a new job or a
    /// change that was not sent. A finished draft is in the service's own list.
    public func pageLeft(_ flow: JobsFormFlow) {
        kept.removeAll { $0 === flow || !$0.isKeptWhenLeft }
        if flow.isKeptWhenLeft { kept.append(flow) }
    }

    /// The form of a new job that was left before it was sent, the newest one.
    public var unsentNewJob: JobsFormFlow? { kept.last { $0.holdsAnUnsentJob } }

    /// The form whose long work has this id, as the jobs' row names it.
    public func form(drafting work: String?) -> JobsFormFlow? {
        guard let work else { return nil }
        return kept.first { $0.waitingRow?.draft == work }
    }

    /// The form of a change to the job, the newest one left.
    public func form(changing job: JobId) -> JobsFormFlow? {
        kept.last { $0.editing?.id == job && $0.isKeptWhenLeft }
    }

    /// The rows the jobs show for the forms kept, oldest first.
    public var rows: [JobsDraftRow] { kept.compactMap(\.waitingRow) }
}

extension JobsFormFlow {
    fileprivate var isKeptWhenLeft: Bool {
        waitingRow != nil || holdsAnUnsentJob || holdsAnUnsentChange
    }

    /// The jobs' row of a form whose check is being drafted or could not be,
    /// or nil at any other stage. It goes by the id of the long work, as
    /// there is no draft yet.
    var waitingRow: JobsDraftRow? {
        guard let work = longWork else { return nil }
        let words: AppWords
        switch stage {
        // One with no check to draft is ready in a moment.
        case .drafting where needsACheck: words = "Not saved: its check is being drafted"
        case .draftFailed where needsACheck:
            words = "Not saved: its check couldn't be drafted"
        case .drafting, .draftFailed: words = "Not saved"
        case .filling, .review: return nil
        }
        return JobsDraftRow(
            draft: work.rawValue,
            opens: editing.map { .jobEdit($0.id) } ?? .jobForm(draft: work.rawValue),
            name: editing.map { jobsName($0.id) } ?? RecordText(values.name), words: words,
            isHeld: false)
    }
}
