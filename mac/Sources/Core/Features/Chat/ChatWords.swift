// The chat area's own words: the words of its values and of its states
// that the shared wording does not have. Where the canvas draws words for a
// state, these are those words; the rest are the app's own, each listed in
// the design's table of the words the app chose.

import LinkRecords
import Words

/// The chat area's words.
public enum ChatWords {
    // The chat's head.

    /// Under the step a held run waits at: why it stands still.
    public static let onHoldWhy: AppWords = "Can't do this while all work is kept on this Mac"
    /// Under that, the way to the switch.
    public static let changeKeepHere: AppWords = "Change"
    /// In a run's working line's place, before the account whose sign-in it
    /// waits for.
    static let waitsForSignIn: AppWords = "Waiting for you to sign in to "
    /// After it.
    static let again: AppWords = " again"
    /// Under that, the way to the account's page.
    public static let signIn: AppWords = "Sign in"
    /// Beside the title of a chat whose model read text from outside.
    static let readOutside: AppWords = "Has read outside text"
    /// Beside the title of a chat begun on the phone.
    static let beganOnPhone: AppWords = "Started on your phone"
    /// The words in an empty composer, by what the chat is doing.
    static let replyPrompt: AppWords = "Reply to Lamplighter"
    static let workingPrompt: AppWords = "Add to this while it works"
    static let waitingPrompt: AppWords = "Add to this while it waits"
    /// While a question is open: a message closes it, and what it asked about
    /// does not run.
    static let askingPrompt: AppWords = "Send a message instead of answering"

    /// In place of the chat while its first read is on its way.
    public static let reading: AppWords = "Loading…"

    /// What VoiceOver calls the head's menu control.
    public static let more: AppWords = "More about this chat"
    /// What VoiceOver calls the composer's field.
    public static let message: AppWords = "Message"
    /// What VoiceOver calls the older rows, which are made only near the
    /// window and so are a group of their own.
    public static let earlierMessages: AppWords = "Earlier messages"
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
    public static let notKnownWhetherSaved: AppWords = "This may not have been saved"
    /// Under a message safe mode holds.
    public static let kept: AppWords = "Waiting for Lamplighter to leave safe mode"
    /// Under a message sent while a run works, until the run reads it.
    public static let next: AppWords = "Waiting for this step to finish"
    /// Under a message that waits: takes it out of the chat.
    public static let remove: AppWords = "Remove"
    /// Under a message that waits for a run: stops the run, and the message is
    /// answered at once.
    public static let sendNow: AppWords = "Send now"
    /// The tooltip of that.
    public static let sendNowHelp: AppWords = "Stops the current work"
    /// Under a waiting message when another session is ahead of it: a job,
    /// whose name goes between the first two parts, or other work.
    public static let waitingBehindJob: AppWords = "Waiting for the job "
    /// After the job's name.
    public static let waitingBehindJobEnd: AppWords = " to finish"
    /// When the work ahead is no job's.
    public static let waitingBehindOther: AppWords = "Waiting for other work to finish"

    // A message the owner changes, and its versions.

    /// Under a message: opens it where it stands, to be changed.
    public static let change: AppWords = "Edit"
    /// What VoiceOver calls the field a message is changed in.
    public static let yourMessage: AppWords = "Your message"
    /// Which version of a message is shown, between the arrows.
    public static func version(_ versions: MessageVersions) -> AppWords {
        "\(countWords(versions.number)) of \(countWords(versions.count))"
    }
    /// The arrow to the version before, and the line in place of the
    /// composer while one is read.
    public static let earlierVersion: AppWords = "Earlier version"
    /// The arrow to the version after.
    public static let laterVersion: AppWords = "Later version"
    /// Beside that line.
    public static let backToLatest: AppWords = "Back to the latest"

    /// The tick in the message's box, with how many changes it undoes, or nil
    /// while they are not known.
    public static func undoChangesSince(_ count: Int?) -> AppWords {
        guard let count else { return "Undo the changes made since" }
        return "Undo the \(countWords(count)) " + (count == 1 ? "change" : "changes")
            + " made since"
    }
    /// What VoiceOver calls the control that lists them.
    public static let showChanges: AppWords = "Show the changes"
    /// And the control that puts the list away.
    public static let hideChanges: AppWords = "Hide the changes"
    /// Under the tick when what was changed could not be read.
    public static let changesNotRead: AppWords = "Couldn't read the changes"
    /// Under the tick while an answer is being written.
    public static let stopToUndo: AppWords = "Stop the answer first to undo its changes"
    static func files(_ count: Int) -> AppWords {
        "\(countWords(count)) " + (count == 1 ? "file" : "files")
    }
    static func facts(_ count: Int) -> AppWords {
        "\(countWords(count)) " + (count == 1 ? "fact" : "facts")
    }
    /// Before a file that was changed by something else since.
    static let staysAsItIs: AppWords = "Stays as it is:"
    /// Before what no undo takes back, such as a message that was sent.
    static let cannotUndo: AppWords = "Can't be undone:"
    /// The list of changes is not the one the owner last saw.
    static let checkTheChanges: AppWords =
        "Check the changes to undo, then send again."
    static let changesNotUndone: AppWords =
        "The changes couldn't be undone. Your message wasn't sent."
    static func notAllUndone(_ undone: Int, of planned: Int) -> AppWords {
        guard undone > 0 else { return changesNotUndone }
        return "\(countWords(undone)) of \(countWords(planned)) changes were undone. "
            + "Your message wasn't sent."
    }

    // A reply.

    /// Above a reply the service cannot rule out was shown before.
    public static let maybeRepeat: AppWords = "You may have already seen this reply"
    /// Under a reply held back and not sent on.
    public static let held: AppWords = "Kept on this Mac"

    // A run's line under its reply, and what ends a run.

    /// The press on the card of a change.
    public static let undo: AppWords = "Undo"
    /// Under an answer: opens the run's details.
    public static let details: AppWords = "Details"
    /// Before the name of the job a message is about.
    public static let aboutJob: AppWords = "About the job "
    /// Under a message about a saved fact, which it opens.
    public static let aboutFact: AppWords = "About a saved fact"
    /// Before the skills a run used.
    public static let used: AppWords = "Used "
    /// Before the model that stepped in when the first one asked could not
    /// answer.
    public static let answeredBy: AppWords = "Answered by "
    /// How a run the owner stopped ended.
    public static let stopped: AppWords = "Stopped"
    /// The controls under a run the owner stopped.
    public static let carryOn: AppWords = "Continue"
    /// Opens the plan to undo what the stopped run did.
    public static func undoThe(_ count: Int) -> AppWords { "Undo the \(countWords(count))" }
    /// Takes the controls away. Nothing is sent.
    public static let leaveIt: AppWords = "Leave it"
    /// Goes to the chat's newest items: from a stretch read around a search
    /// hit, and after the owner scrolled up.
    public static let goToNewest: AppWords = "Jump to latest"
    /// What "Continue" sends, as the owner's own message.
    public static let carryOnMessage: AppWords = "Continue."
    /// Under a run that stopped at a limit you set: opens where it is set.
    public static let changeLimit: AppWords = "Change limit"
    /// Carries the run on with the model on this Mac, which has no price.
    public static let carryOnHere: AppWords = "Continue with the model on this Mac"

    // A finished undo, as a line in the chat.

    static func undid(_ undone: Int, of planned: Int) -> AppWords {
        undone == planned
            ? "Undid \(countWords(undone)) " + (undone == 1 ? "change" : "changes")
            : "Undid \(countWords(undone)) of \(countWords(planned)) changes"
    }
    static let undoing: AppWords = "Undoing"
    /// On the card of a run's changes, once an undo put back some of them.
    static func undone(_ undone: Int, of changes: Int) -> AppWords {
        undone >= changes ? "Undone" : "\(countWords(undone)) of \(countWords(changes)) undone"
    }

    // The list of a chat.

    /// At the top of the list while an older page is read.
    public static let readingOlder: AppWords = "Loading earlier messages"
    /// On the home page, after the chat the shell showed was deleted.
    public static let deleted: AppWords = "The chat you had open was deleted."

    // The details panel.

    /// The part of the panel on how the check judged the run. The panel's
    /// title is the run line's link, "Details".
    public static let result: AppWords = "Result"
    /// The part on what the run changed.
    public static let changes: AppWords = "Changes"
    /// The part on what it made.
    public static let created: AppWords = "Created"
    /// The part on the files and pages it read.
    public static let sources: AppWords = "Sources"
    /// The part on what it cost and how long it took.
    public static let usage: AppWords = "Usage"
    /// The part on where an answer's time went.
    public static let timeByStep: AppWords = "Time by step"
    /// The models' own share of it.
    static let modelsWork: AppWords = "Thinking and writing"
    /// Opens the list of what each answer of a chat cost, or took.
    public static let costByMessage: AppWords = "Cost by message"
    /// The same, for a chat that cost nothing.
    public static let timeByMessage: AppWords = "Time by message"
    /// In that list, for an answer to no message.
    public static let noMessage: AppWords = "No message"
    /// Leads from one answer's details to the chat's.
    public static let detailsOfChat: AppWords = "Details of this chat"
    /// The part on its tokens.
    public static let tokens: AppWords = "Tokens"
    /// All that was sent to the model.
    public static let tokensInput: AppWords = "Input"
    /// What of it the model read from its cache.
    public static let tokensCached: AppWords = "From cache"
    /// All that the model wrote.
    public static let tokensOutput: AppWords = "Output"
    /// The part on the models the run used.
    public static let model: AppWords = "Model"
    /// The lines of the part "Usage".
    static let time: AppWords = "Time"
    static let waiting: AppWords = "Waiting for you"
    static let noWait: AppWords = "None"
    static let cost: AppWords = "Cost"
    static let costAtLeast: AppWords = "Cost, at least"
    /// At the end of a model's row, when it runs here.
    public static let onThisMac: AppWords = "On this Mac"
    /// A length of time in the least room: "0.4 s", "39 s", "3 min 20 s",
    /// "2 h 5 min".
    static func shortTime(seconds: Double) -> AppWords {
        let tenths = Int((max(seconds, 0) * 10).rounded())
        let whole = Int(max(seconds, 0).rounded())
        if tenths == 0 { return "under 0.1 s" }
        if tenths < 100 { return tenthsWords(tenths) + " s" }
        if whole < 60 { return "\(whole) s" }
        if whole < 3_600 {
            return "\(whole / 60) min" + (whole % 60 == 0 ? "" : " \(whole % 60) s")
        }
        let minutes = whole / 60 % 60
        return "\(countWords(whole / 3_600)) h" + (minutes == 0 ? "" : " \(minutes) min")
    }
    /// "0.4", or "3" when there is no tenth to say.
    private static func tenthsWords(_ tenths: Int) -> AppWords {
        tenths % 10 == 0 ? "\(tenths / 10)" : "\(tenths / 10).\(tenths % 10)"
    }
    /// After the first changes the panel names.
    public static func andMore(_ count: Int) -> AppWords { "and \(countWords(count)) more" }
    /// The links under what changed.
    public static let beforeAndAfter: AppWords = "Before and after"
    // One step in full.

    /// The step panel's title.
    static func stepOf(_ step: Int, _ steps: Int) -> AppWords {
        "Step \(countWords(step)) of \(countWords(steps))"
    }
    /// When a call ran, and how long it took when its result is saved.
    static func ranAt(_ time: AppWords, seconds: Double?) -> AppWords {
        guard let seconds else { return "At " + time }
        return "At " + time + ", took " + shortTime(seconds: seconds)
    }
    /// How long an answer took, as it is read aloud. The screen shows the time alone.
    public static func took(_ time: AppWords) -> AppWords { "Took " + time }
    /// How long a step took, under it once it is opened.
    static func took(seconds: Double) -> AppWords { "Took " + shortTime(seconds: seconds) }
    /// The control that shows the rest of a text, with its count of lines
    /// when that is known.
    static func showAll(lines: Int?) -> AppWords {
        guard let lines, lines > 1 else { return "Show all" }
        return "Show all \(countWords(lines)) lines"
    }
    /// Under a text whose hidden characters are left out.
    public static func hiddenLeftOut(_ count: Int) -> AppWords {
        count == 1
            ? "1 hidden character left out"
            : "\(countWords(count)) hidden characters left out"
    }
    /// Shows the hidden characters, each by its name.
    public static let showHidden: AppWords = "Show them"
    /// Leaves them out again.
    public static let leaveHiddenOut: AppWords = "Hide them"
    /// Over what a web page says, and over the sites a search found.
    public static let fromTheWeb: AppWords = "From the web"
    /// Opens the step's panel, with the record exactly as it was saved.
    public static let fullRecord: AppWords = "Full record"
    /// The step panel's part with the call as it was saved.
    public static let input: AppWords = "Input"
    /// Its part on whether the owner was asked.
    public static let wasItAsked: AppWords = "Permission"
    /// Its part with the result as it was saved.
    public static let output: AppWords = "Output"
    /// Its closed part with the model's own words.
    static let modelNote: AppWords = "Model's note"
    /// Whether the owner was asked, by what the rules decided.
    static let decision = WordTable<Decision>([
        .allow: "Not needed",
        .ask: "Asked you",
        .deny: "Blocked",
        .skipped: "Didn't run",
    ])
    /// Its title when the words sum up what the model thought.
    static let thinkingSummary: AppWords = "Thinking, summarized"
    /// Under a result the tool reported as a failure.
    public static let toolFailed: AppWords = "The tool failed"
    /// The control that opens the next call.
    static let nextCall: AppWords = "Next call"
    /// The step panel's title until its step is read.
    public static let step: AppWords = "Step"
    static func stepNumbered(_ step: Int) -> AppWords { "Step \(countWords(step))" }
    /// The control that goes back to the run's steps.
    public static let allSteps: AppWords = "All steps"
    /// What VoiceOver calls a panel's close control.
    public static let closePanel: AppWords = "Close"
    /// What VoiceOver calls the answer over a page's box.
    public static let answer: AppWords = "Answer"
    /// The link from that answer to its chat.
    public static let openAsChat: AppWords = "Open as a chat"
    /// The tooltip of that answer's close control.
    public static let closeAnswerTip: AppWords = "Close this answer. Its chat stays in your list"
    /// The tooltip of that close control.
    public static let closePanelTip: AppWords = "Close this panel"
    /// What VoiceOver says of a part that opens only when asked, open.
    public static let shown: AppWords = "Open"
    /// And closed.
    public static let closed: AppWords = "Closed"

    // The undo panel. Its title is the run line's link, "Undo".

    /// The plan's scope: the run's own changes.
    public static let thisRun: AppWords = "This run"
    /// The plan's groups.
    static let willBeUndone: AppWords = "Will be undone"
    static let leftAlone: AppWords = "Left alone"
    static let cannotBeUndone: AppWords = "Can't be undone"
    /// The yes, with how many it puts back.
    static func undoChanges(_ count: Int) -> AppWords {
        count == 1 ? "Undo 1 change" : "Undo \(countWords(count)) changes"
    }
    /// Under the name of what one change of a run touched.
    static let changedOne: AppWords = "Changed"
    /// Under a command a run ran.
    static let ranOne: AppWords = "Ran"
    /// Under what a reminder says.
    static let setAReminder: AppWords = "Set a reminder"
    /// The no, which closes the panel.
    public static let keepEverything: AppWords = "Cancel"
    /// The link to the changes before and after.
    public static let seeEachFile: AppWords = "See before and after"
    /// Beside an action put right by a second action.
    static let putRightBySecondAction: AppWords = "Reversed with a new action"
    /// Beside one whose second action may have run already, in an undo that
    /// was cut off.
    static let mayBeUndoneTwice: AppWords = "An earlier undo may have done this already"
    /// Beside an action whose earlier state is not known for sure.
    static let notKnownForSure: AppWords = "May not go back exactly as it was"
    /// Over what the undo could not put back.
    public static let notPutBack: AppWords = "Couldn't be undone"

    // Before and after. Its title is the details' link, "Before and after".

    /// Under an action that did not plainly happen, by its state.
    static let effectState = WordTable<EffectState>([
        .intended: "May not have happened: Lamplighter stopped partway",
        .failed: "Didn't happen",
        .unknown: "May not have happened",
        .undone: "Undone",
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
    public static let notShown: AppWords = "Can't show this file here"
    /// The control that shows the actions past the first.
    public static func showTheOther(_ count: Int) -> AppWords {
        "Show the other \(countWords(count))"
    }
}
