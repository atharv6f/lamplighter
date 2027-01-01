// The line under a chat's answer that says a job set up there goes on by itself
// now, or that one was changed there, with the way to its page. The proposal's own
// line among the steps only says that the owner said yes. A check goes on in the chat
// itself, so it has a row of its own there.

import LinkRecords
import Words

/// A job the owner said yes to in the chat.
public struct KeptJobRow: Sendable, Equatable {
    /// The question they said yes to.
    public let id: QuestionId
    /// The job.
    public let job: JobId
    /// Its name.
    public let name: RecordText
    /// Whether nothing came after it in the chat. Only then is there an Undo
    /// beside it: later the job has a life of its own, and its page deletes it.
    public let isLast: Bool
}

/// A check the owner said yes to in the chat, where it lives.
public struct KeptCheckRow: Sendable, Equatable {
    /// The question they said yes to.
    public let id: QuestionId
    /// The check.
    public let job: JobId
    /// Whether nothing came after it in the chat. Only then does it ask here whether
    /// it is finished: later that is asked at the chat's end, under what made it so.
    public let isLast: Bool
}

/// A job the owner said yes to a change of in the chat.
public struct ChangedJobRow: Sendable, Equatable {
    /// The question they said yes to.
    public let id: QuestionId
    /// The run that asked it. The change can be undone while it is the job's
    /// last one, and the service says which run made that.
    public let run: RunId
    /// The job.
    public let job: JobId
    /// Its name.
    public let name: RecordText
}

/// The words of those lines.
public enum KeptJobWords {
    /// After the job's name.
    public static let isInJobs: AppWords = " is in Jobs."
    /// After the name of a job that was changed.
    public static let isChanged: AppWords = " is changed."
    /// Takes the job, or the change, away again.
    public static let undo: AppWords = "Undo"
    /// Opens the job's page.
    public static let open: AppWords = "Open"
}

/// The jobs the owner said yes to, new or changed, by the run that asked, in the
/// order of the chat.
func keptJobs(in items: [Item]) -> [RunId: [ChatRow]] {
    let newest = items.last { $0.run != nil }?.run
    var kept: [RunId: [ChatRow]] = [:]
    for case .question(let question) in items where question.ending == .yes {
        guard let draft = question.proposesJob else { continue }
        if draft.watch != nil {
            // A change to a check is undone in the chat itself.
            guard draft.before == nil else { continue }
            kept[question.run, default: []].append(
                .keptCheck(
                    KeptCheckRow(
                        id: question.id, job: draft.job.id, isLast: question.run == newest)))
        } else if draft.before == nil {
            kept[question.run, default: []].append(
                .keptJob(
                    KeptJobRow(
                        id: question.id, job: draft.job.id, name: jobsName(draft.job),
                        isLast: question.run == newest)))
        } else if draft.changed != ["enabled"] {
            // A pause has its own way back, on the job's page.
            let row = ChangedJobRow(
                id: question.id, run: question.run, job: draft.job.id,
                name: jobsName(draft.job))
            // Only the last change of a job can be undone, so it has one line.
            kept[question.run, default: []].removeAll { $0.changes(row.job) }
            kept[question.run, default: []].append(.changedJob(row))
        }
    }
    return kept
}

extension ChatRow {
    /// Whether this is the line that says the job was changed.
    fileprivate func changes(_ job: JobId) -> Bool {
        if case .changedJob(let row) = self { return row.job == job }
        return false
    }
}

extension JobGetReturns {
    /// Whether the change this line of a chat tells of is still the job's last.
    public func lastChanged(by row: ChangedJobRow) -> Bool { lastChange?.run == row.run }
}
