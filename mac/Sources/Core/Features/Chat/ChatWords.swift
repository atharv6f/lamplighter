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

    /// In place of the chat while its first read is on its way.
    public static let reading: AppWords = "Reading this chat…"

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
    public static let maybeRepeat: AppWords = "You may have seen this reply before the restart"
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
    /// Leaves a stretch read around a search hit for the chat's newest
    /// items.
    public static let goToNewest: AppWords = "Go to the newest"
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
    /// On a run's line and in its details, once an undo put back some of
    /// what it changed.
    static func undone(_ undone: Int, of changes: Int) -> AppWords {
        undone >= changes ? "Undone" : "\(countWords(undone)) of \(countWords(changes)) undone"
    }

    // The list of a chat.

    /// The control back to the newest rows.
    public static let goToTheNewest: AppWords = "Go to the newest"
    /// Over the list when rows came below what the owner reads.
    public static let newBelow: AppWords = "New below"
    /// At the top of the list while an older page is read.
    public static let readingOlder: AppWords = "Reading earlier messages"
    /// On the home page, after the chat the shell showed was deleted.
    public static let deleted: AppWords = "The chat you had open was deleted."

    // The details panel.

    /// The part of the panel on how the check judged the run. The panel's
    /// title is the run line's link, "Details".
    public static let result: AppWords = "Result"
    /// The part on what the run changed.
    public static let whatChanged: AppWords = "What changed"
    /// The part that lists the run's steps.
    public static let steps: AppWords = "Steps"
    /// The part with the run's facts.
    public static let runHeading: AppWords = "Run"
    /// The fact of the models the run called.
    public static let model: AppWords = "Model"
    /// The fact of the permission mode it ran under.
    public static let mode: AppWords = "Mode"
    /// The fact of how long it took.
    public static let took: AppWords = "Took"
    /// The fact of what it cost.
    public static let cost: AppWords = "Cost"
    /// The fact of what left this Mac.
    public static let leftThisMac: AppWords = "Left this Mac"
    /// The fact of the code that ran.
    public static let version: AppWords = "Version"
    /// The model on this Mac, by where it runs.
    public static let onThisMac: AppWords = "On this Mac"
    /// Nothing left this Mac.
    public static let nothing: AppWords = "Nothing"
    /// The cost of a run on the model on this Mac alone.
    public static let noPriceHere: AppWords = "Nothing. The model on this Mac has no price"
    /// The cost of a run that called a model with no price and a priced one.
    static func atLeast(_ sum: Money) -> AppWords {
        "At least \(moneyWords(sum)). The model on this Mac has no price"
    }
    /// What left this Mac: the paid model's calls, and steps that send.
    static let paidModelCalls: AppWords = "Its calls to a paid model"
    static func outwardSteps(_ count: Int) -> AppWords {
        count == 1
            ? "1 step that sends off this Mac" : "\(countWords(count)) steps that send off this Mac"
    }
    /// How long the run took, and its model calls.
    static func took(seconds: Double, steps: Int) -> AppWords {
        duration(seconds: seconds) + ", " + (steps == 1 ? "1 step" : "\(countWords(steps)) steps")
    }
    /// A length of time: "under a second", "41 seconds", "3 minutes",
    /// "2 hours". Whole units, rounded down, so a run never reads longer
    /// than it was.
    static func duration(seconds: Double) -> AppWords {
        let whole = Int(max(seconds, 0))
        switch whole {
        case 0: return "under a second"
        case 1: return "1 second"
        case 2..<60: return "\(whole) seconds"
        case 60..<120: return "1 minute"
        case 120..<3_600: return "\(whole / 60) minutes"
        case 3_600..<7_200: return "1 hour"
        default: return "\(countWords(whole / 3_600)) hours"
        }
    }
    /// After the first changes the panel names.
    public static func andMore(_ count: Int) -> AppWords { "and \(countWords(count)) more" }
    /// The links under what changed.
    public static let beforeAndAfter: AppWords = "Before and after"
    /// The last step of a run that replied.
    static let wroteTheReply: AppWords = "Wrote the reply"
    /// What the result says of the check that gave it, after its evidence.
    static let claimsOnly: AppWords =
        "The built-in check looks only at whether each action happened. Nothing tested whether the work itself is right."
    static let necessaryOnly: AppWords =
        "This check looks only for what is plainly wrong. The work may still be wrong."
    static let verifies: AppWords = "This check tested the work itself."
    static let notJudged: AppWords = "No check judged this run."
    static let missedPlanted: AppWords = "When it was tested, this check missed a planted mistake."
    static let notTested: AppWords = "This check has not been tested on planted mistakes."
    /// When a run's items are older than the chat has read, the panel
    /// counts its steps instead of listing them.
    static func stepsCounted(steps: Int, calls: Int) -> AppWords {
        (steps == 1 ? "1 step" : "\(countWords(steps)) steps") + ", "
            + (calls == 1 ? "1 tool call" : "\(countWords(calls)) tool calls")
    }

    // One step in full.

    /// The step panel's title.
    static func stepOf(_ step: Int, _ steps: Int) -> AppWords {
        "Step \(countWords(step)) of \(countWords(steps))"
    }
    /// When a call ran, and how long it took when its result is saved.
    static func ranAt(_ time: AppWords, seconds: Double?) -> AppWords {
        guard let seconds else { return "At " + time + "." }
        return "At " + time + ". It took " + duration(seconds: seconds) + "."
    }
    /// The step panel's part with the saved call.
    public static let callAsSaved: AppWords = "The call, as saved"
    /// Its part on whether the owner was asked.
    public static let wasItAsked: AppWords = "Was it asked?"
    /// Its part with the saved result.
    public static let resultAsSaved: AppWords = "Its result, as saved"
    /// Its closed part with the model's own words.
    public static let whatTheModelWrote: AppWords = "What the model wrote"
    /// Whether the owner was asked, by what the rules decided.
    static let decision = WordTable<Decision>([
        .allow: "No.",
        .ask: "Yes.",
        .deny: "No. It was refused.",
        .skipped: "No. It did not run.",
    ])
    /// Beside the model's words, which nothing checked.
    static let ownWordsNotChecked: AppWords = "its own words, not checked"
    static let summaryNotChecked: AppWords = "a summary of its thinking, not checked"
    /// Under a result the tool reported as a failure.
    public static let toolFailed: AppWords = "The tool reported a failure."
    /// The control that opens the next call.
    static let nextCall: AppWords = "Next call"
    static func stepNumbered(_ step: Int) -> AppWords { "Step \(countWords(step))" }
    /// The control that goes back to the run's steps.
    public static let allSteps: AppWords = "All steps"
    /// What VoiceOver calls a panel's close control.
    public static let closePanel: AppWords = "Close"
    /// The tooltip of that close control.
    public static let closePanelTip: AppWords = "Close this panel"
    /// What VoiceOver says of a part that opens only when asked, open.
    public static let shown: AppWords = "Open"
    /// And closed.
    public static let closed: AppWords = "Closed"

    // The undo panel. Its title is the run line's link, "Undo".

    /// Above the plan.
    public static let readThePlan: AppWords =
        "Read the plan first. Nothing changes until you agree."
    /// The plan's scope: the run's own changes.
    public static let thisRun: AppWords = "This run"
    /// The plan's groups.
    static let willBeUndone: AppWords = "Will be undone"
    static let leftAlone: AppWords = "Left alone"
    static let cannotBeUndone: AppWords = "Cannot be undone"
    /// The yes, with how many it puts back.
    static func undoChanges(_ count: Int) -> AppWords {
        count == 1 ? "Undo 1 change" : "Undo \(countWords(count)) changes"
    }
    /// The no, which closes the panel.
    public static let keepEverything: AppWords = "Keep everything"
    /// The link to the changes before and after.
    public static let seeEachFile: AppWords = "See each file, before and after"
    /// Beside an action put right by a second action.
    static let putRightBySecondAction: AppWords =
        "Put right by a second action, not by restoring files."
    /// Beside an action whose earlier state is not known for sure.
    static let notKnownForSure: AppWords = "What it was before is not known for sure."
    /// Over what the undo could not put back.
    public static let notPutBack: AppWords = "Not put back"

    // Before and after. Its title is the details' link, "Before and after".

    /// Above the changes.
    public static let changesFromRecord: AppWords =
        "Each change this run made, from the record. A file's contents before and after are shown when asked."
    /// Under an action that did not plainly happen, by its state.
    static let effectState = WordTable<EffectState>([
        .intended: "It may or may not have happened: Lamplighter stopped as it began.",
        .failed: "It did not happen.",
        .unknown: "It is not known whether it happened.",
        .undone: "It happened, and an undo put it back.",
    ])
    /// What happened to a path.
    static func newPath(kind: String) -> AppWords {
        switch kind {
        case "file": "New file"
        case "dir": "New folder"
        case "link": "New link"
        default: "New"
        }
    }
    static let removed: AppWords = "Removed"
    static let changed: AppWords = "Changed"
    /// The controls that read a file's contents.
    public static let showBefore: AppWords = "Show before"
    /// And after.
    public static let showAfter: AppWords = "Show after"
    /// In place of contents that are not text, or could not be read.
    public static let notShown: AppWords = "These contents cannot be shown here."
    /// The control that shows the actions past the first.
    public static func showTheOther(_ count: Int) -> AppWords {
        "Show the other \(countWords(count))"
    }
}
