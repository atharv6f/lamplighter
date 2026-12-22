// The note beside a chat's name when its runs work in a copy of one or more
// repositories: "A copy of site-tools", or for a review's copy, which its
// runs only read, "A read-only copy of site-tools". The copy's record, from
// `copy.list`, gives the repositories' names.

import LinkRecords
import Words

/// The note for a chat that works in a copy.
public struct QuestionsCopyNote: Sendable, Equatable {
    /// The words before the repositories' names.
    public let words: AppWords
    /// The repositories, without their owners' names.
    public let repos: String
}

/// The note for `session`, from the copies listed, or nil when the session
/// works in no copy or the list does not hold its copy.
public func questionsCopyNote(_ session: Session, copies: [Copy]) -> QuestionsCopyNote? {
    guard let workspace = session.workspace,
        let copy = copies.first(where: { $0.id == workspace })
    else { return nil }
    return QuestionsCopyNote(
        words: copy.forReview ? QuestionsCopyWords.readOnly : QuestionsCopyWords.copy,
        repos: repoNames(copy.repos))
}

/// The words of the note.
public enum QuestionsCopyWords {
    /// Before the name of a coding copy's repository.
    public static let copy: AppWords = "A copy of"
    /// Before the name of a review's copy's repository.
    public static let readOnly: AppWords = "A read-only copy of"
}
