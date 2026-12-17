// The chat area's own words: the words of its values and of its states
// that the shared wording does not have. Where the canvas draws words for a
// state, these are those words; the rest are the app's own, each listed in
// the design's table of the words the app chose.

import LinkRecords
import Words

/// The chat area's words.
public enum ChatWords {
    // The chat's head.

    /// Beside the title while a run works, with its step.
    static func working(step: Int) -> AppWords { "Working, step \(step)" }
    /// Beside the title while the chat waits for a worker.
    static let waiting: AppWords = "Waiting its turn"
    /// Beside the title of a private chat.
    static let privateChat: AppWords = "Private. Only the model on this Mac, and nothing leaves it."
    /// Beside the title of a chat whose model read text from outside.
    static let readOutside: AppWords = "Has read outside text"
    /// Beside the title of a chat begun on the phone.
    static let beganOnPhone: AppWords = "Began on your phone"
    /// The words in an empty composer, by what the chat is doing.
    static let replyPrompt: AppWords = "Reply to Lamplighter"
    static let workingPrompt: AppWords = "Add to this while it works"
    static let waitingPrompt: AppWords = "Add to this while it waits"

    /// What VoiceOver calls the head's menu control.
    public static let more: AppWords = "More about this chat"
    /// What VoiceOver calls the composer's field.
    public static let message: AppWords = "Message"
    /// What VoiceOver calls the round button that sends.
    public static let send: AppWords = "Send"
    /// What VoiceOver calls the round button that stops the run.
    public static let stop: AppWords = "Stop"

    // A message between the press and the stream.

    /// Under a message on its way.
    public static let sending: AppWords = "sending"
    /// Under a message the service answered for.
    public static let sent: AppWords = "sent"
    /// Under a message the service could not say it saved.
    public static let notKnownWhetherSaved: AppWords = "It is not known whether this was saved"
    /// Under a message safe mode holds.
    public static let kept: AppWords = "Waiting: Lamplighter is in safe mode. Nothing has run."
    /// Under a message the owner took back.
    public static let takenBack: AppWords = "Taken back. It did not run."
    /// Under a waiting message when another session is ahead of it: a job,
    /// whose name goes between the first two parts, or other work.
    public static let waitingBehindJob: AppWords =
        "Waiting its turn. Lamplighter is finishing the job "
    /// After the job's name.
    public static let waitingBehindJobEnd: AppWords = " first."
    /// When the work ahead is no job's, or a private one's.
    public static let waitingBehindOther: AppWords =
        "Waiting its turn. Lamplighter is finishing other work first."

    // A reply.

    /// Above a reply the service cannot rule out was shown before.
    public static let maybeRepeat: AppWords = "This reply may be a repeat"
    /// Under a reply held back and not sent on.
    public static let held: AppWords = "Kept on this Mac, not sent on"

    // A run's line under its reply, and what ends a run.

    /// The links on a run's line.
    public static let undo: AppWords = "Undo"
    /// The link that opens the run's details.
    public static let details: AppWords = "Details"
    /// Before the skills a run used.
    public static let used: AppWords = "Used "
    /// The facts a run's line may say.
    public static let nothingLeftThisMac: AppWords = "Nothing left this Mac"
    /// A run whose reply says more or less than its action ledger.
    public static let recordDiffers: AppWords = "The reply and the record differ"
    /// Before what the action ledger shows, when the reply differs from it.
    public static let recordShows: AppWords = "The record shows "
    /// The controls under a run the owner stopped.
    public static let carryOn: AppWords = "Carry on"
    /// Opens the plan to undo what the stopped run did.
    public static func undoThe(_ count: Int) -> AppWords { "Undo the \(countWords(count))" }
    /// Takes the controls away. Nothing is sent.
    public static let leaveIt: AppWords = "Leave it"
    /// What "Carry on" sends, as the owner's own message.
    public static let carryOnMessage: AppWords = "Carry on."
    /// The controls under a run that stopped at the day's cap.
    public static let raiseTheCap: AppWords = "Raise today's cap"
    /// Carries the run on with the model on this Mac, which has no price.
    public static let carryOnHere: AppWords = "Carry on with the model on this Mac"
    /// Under a private run that wrote files in the work folder, which other
    /// chats can read.
    public static func privateWrote(_ count: Int) -> AppWords {
        let files: AppWords = count == 1 ? "1 file" : "\(countWords(count)) files"
        return "This chat wrote \(files) in the work folder. The work folder is shared: "
            + "a chat that is not private can read that file later, and its model may not be "
            + "on this Mac."
    }
    /// The link under it, to the page on what private covers.
    public static let whatPrivateDoesNotCover: AppWords = "What private does not cover"

    // A finished undo, as a line in the chat.

    static func undid(_ undone: Int, of planned: Int) -> AppWords {
        undone == planned
            ? "Undid \(countWords(undone)) " + (undone == 1 ? "change" : "changes")
            : "Undid \(countWords(undone)) of \(countWords(planned)) changes"
    }
    static let undoing: AppWords = "Undoing"

    // The list of a chat.

    /// The control back to the newest rows.
    public static let goToTheNewest: AppWords = "Go to the newest"
    /// Over the list when rows came below what the owner reads.
    public static let newBelow: AppWords = "New below"
    /// At the top of the list while an older page is read.
    public static let readingOlder: AppWords = "Reading earlier messages"
}
