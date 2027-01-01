// The line under a chat's answer that says a job set up there goes on by itself
// now, with the way to its page. The proposal's own line among the steps only
// says that the owner said yes. A check goes on in the chat itself, so it has a row of
// its own there.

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

/// The words of that line.
public enum KeptJobWords {
    /// After the job's name.
    public static let isInJobs: AppWords = " is in Jobs."
    /// Takes the job away again.
    public static let undo: AppWords = "Undo"
    /// Opens the job's page.
    public static let open: AppWords = "Open"
}

/// The jobs the owner said yes to, by the run that proposed each, in the order
/// of the chat.
func keptJobs(in items: [Item]) -> [RunId: [ChatRow]] {
    let newest = items.last { $0.run != nil }?.run
    var kept: [RunId: [ChatRow]] = [:]
    for case .question(let question) in items where question.ending == .yes {
        guard let draft = newJob(in: question) else { continue }
        guard draft.watch == nil else {
            kept[question.run, default: []].append(
                .keptCheck(
                    KeptCheckRow(
                        id: question.id, job: draft.job.id, isLast: question.run == newest)))
            continue
        }
        kept[question.run, default: []].append(
            .keptJob(
                KeptJobRow(
                    id: question.id, job: draft.job.id, name: jobsName(draft.job),
                    isLast: question.run == newest)))
    }
    return kept
}
