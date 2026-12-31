// The words of the comments on an artifact: in the message box, in the chat
// and on the cards beside the page.

import LinkRecords
import Words

/// The words of the comments on an artifact.
public enum CommentWords {
    /// Before the name of the part a comment is on, and after it.
    public static let onStart: AppWords = "On “"
    /// After the name.
    public static let onEnd: AppWords = "”"
    /// For a comment on no one part.
    public static let onAll: AppWords = "On all of it"
    /// In the empty message box beside an artifact.
    public static let prompt: AppWords = "Ask, or change it"
    /// What VoiceOver calls the cross that lets a pressed part go.
    public static let letGo: AppWords = "Write to the chat instead"
    /// Over what the owner wrote, on a card.
    public static let you: AppWords = "You"
    /// Over an answer.
    public static let lamplighter: AppWords = "Lamplighter"
    /// In an answer's place while it is worked on.
    public static let working: AppWords = "Working on it"

    /// What was done for a comment so far. Nil for a step this app does not know.
    public static func did(_ step: CommentStep) -> AppWords? {
        switch step {
        case .wroteChange: "Wrote a change"
        case .changeDidNotFit: "The change didn't fit, trying again"
        default: nil
        }
    }

    /// Takes back what a comment changed.
    public static let undo: AppWords = "Undo"
    /// Keeps it, and puts the card away.
    public static let keep: AppWords = "Keep"
    /// Puts away an answer that changed nothing.
    public static let close: AppWords = "Close"
    /// Opens the field to say more under an answer.
    public static let reply: AppWords = "Reply"
    /// In that field while it is empty.
    public static let replyPrompt: AppWords = "Reply"
    /// Under what the owner wrote, when nothing of it was saved.
    public static let notSaved: AppWords = "Not saved"
    /// Under an answer whose change was taken back.
    public static let undone: AppWords = "Undone"
    /// Takes back all that is done.
    public static let undoAll: AppWords = "Undo all"
    /// Keeps all that is done.
    public static let keepAll: AppWords = "Keep all"
    /// Before an Undo that would lose a later change in the same place.
    public static let changedAfter: AppWords = "Something here changed after this. Undo that too?"
    /// Yes to that.
    public static let undoToo: AppWords = "Undo both"
    /// No to that.
    public static let leaveIt: AppWords = "Leave it"

    /// How many comments are done.
    public static func done(_ count: Int) -> AppWords { "\(count) done" }
}
