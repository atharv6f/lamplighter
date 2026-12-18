// What a coding chat's details say of the copy its runs work in, as on
// "ChatCodeDetails": how much the copy has changed against the commit it
// started from, read with `copy.changes`, and the way to the whole change.

import LinkRecords
import Words

/// The copy's part of a chat's details.
public enum QuestionsCopyChanges: Sendable, Equatable {
    /// How much changed, in the app's words.
    case counted(AppWords)
    /// Why the service could not read the change, in its words.
    case problem(MarkedText)
}

/// The copy's part, from the read of its change.
public func questionsCopyChanges(_ read: CopyChangesReturns) -> QuestionsCopyChanges {
    if let problem = read.problem { return .problem(problem) }
    return .counted(
        QuestionsCopyChangesWords.changed(
            files: read.files.count, added: read.added, removed: read.removed))
}

/// The words of the copy's part.
public enum QuestionsCopyChangesWords {
    /// Over the part.
    public static let heading: AppWords = "In the copy"
    /// The link to the whole change.
    public static let seeTheChange: AppWords = "See the change"

    /// How much the copy changed since it was made.
    public static func changed(files: Int, added: Int, removed: Int) -> AppWords {
        guard files > 0 else { return "Nothing has changed since the copy was made." }
        let what: AppWords = files == 1 ? "1 file" : "\(countWords(files)) files"
        return "\(what) changed since the copy was made: \(lines(added)) added, "
            + "\(lines(removed)) removed."
    }

    private static func lines(_ count: Int) -> AppWords {
        count == 1 ? "1 line" : "\(countWords(count)) lines"
    }
}
