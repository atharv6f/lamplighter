// The activity area's own words: the words of its values and of its states
// that the shared wording does not have.

import LinkRecords
import Words

/// The activity area's words.
public enum ActivityWords {
    /// The page's title, which is also its place in the side menu.
    public static let title: AppWords = "Activity"

    /// In place of a chat's name while it has no words to go by.
    public static let unnamed: AppWords = "A chat with no words yet"

    /// The link from a run to its job's page.
    public static let openJob: AppWords = "Open the job"
    /// The same, to its chat's page.
    public static let openChat: AppWords = "Open the chat"
    /// Starts the run again.
    public static let runAgain: AppWords = "Run it again"
    /// The question the owner answers once for a run, for the audit.
    public static let wasItRight: AppWords = "Was it right?"
    /// Its answers.
    public static let right: AppWords = "Right"
    /// The same.
    public static let wrong: AppWords = "Wrong"
    /// On a failed run whose job was removed, which leaves only "Done".
    public static let removedJobsRunNote: AppWords =
        "Its job was removed, so it can't run again."
    /// A pass whose check verifies the result.
    public static let verified: AppWords = "Verified"
    /// A chat's run that changed nothing.
    public static let answered: AppWords = "Answered"
    /// A run whose check failed.
    public static let failed: AppWords = "Failed"
    /// A job's run that said it couldn't do its work.
    public static let couldNotFinish: AppWords = "Couldn't finish"
    /// A run whose check could not say.
    public static let notChecked: AppWords = "Not checked"
    /// The same, once the owner marked it as seen.
    public static let notCheckedSeen: AppWords = "Not checked. Seen by you"
    /// A run with no verdict yet.
    public static let stillRunning: AppWords = "Still running"

    /// A due time that ran, when nothing more is known of its run.
    public static let ran: AppWords = "Ran"
    /// A due time whose run asked the owner and waits.
    public static let waitingForYou: AppWords = "Waiting for your answer"
    /// The labels of its two groups.
    public static let today: AppWords = "Today"
    /// The way back to the board.
    public static let backToActivity: AppWords = "Activity"
    /// What the audit is for, under its title, "Was it right?".
    public static let auditLead: AppWords =
        "Each week Lamplighter picks 10 runs that passed. "
        + "You say whether each was in fact right."
    /// Which run of the sample the card shows.
    public static func auditRunOf(_ number: Int, _ count: Int) -> AppWords {
        "This is run \(number) of \(count)."
    }
    /// The label of the box around a sampled run's reply.
    public static let replyAsDelivered: AppWords = "The reply, as it was delivered"
    /// The names of a sampled run's rows.
    public static let itChanged: AppWords = "It changed"
    /// The same.
    public static let verdict: AppWords = "Verdict"
    /// The same.
    public static let evidence: AppWords = "Evidence"
    /// A run that changed nothing, or a check that gave no evidence.
    public static let nothing: AppWords = "Nothing"
    /// How many changes a run made.
    public static func changes(_ count: Int) -> AppWords {
        count == 1 ? "1 change" : "\(count) changes"
    }
    /// Why the check passed a run.
    public static let passedBuiltIn: AppWords =
        "Passed. The built-in check looks only at whether each change happened."
    /// The same, for a job's own check, followed by its strength.
    public static let passedJobsCheck: AppWords = "Passed. The job's own check"
    /// The same, for a chat's check, followed by its id and its strength.
    public static let passedCheck: AppWords = "Passed. The check "
    /// A check's strength, after its name.
    public static let whichVerifies: AppWords = ", which verifies."
    /// The same.
    public static let whichShowsLittle: AppWords =
        ", which shows only that nothing obviously went wrong."
    /// The question under a sampled run.
    public static let wasThisRight: AppWords = "Was this right?"
    /// Leaves a run without a label for now.
    public static let skip: AppWords = "Skip"
    /// When only skipped runs are left without a label.
    public static func skippedLeft(_ count: Int) -> AppWords {
        count == 1
            ? "You skipped 1 run of this week's sample."
            : "You skipped \(count) runs of this week's sample."
    }
    /// Brings the skipped runs back.
    public static let seeSkippedAgain: AppWords = "See them again"
    /// When every run of the sample has its label.
    public static let allLabelled: AppWords =
        "Every run of this week's sample has its label. The next sample comes next week."
    /// When no run passed this week.
    public static let nothingToLabel: AppWords =
        "No run passed this week, so there is nothing to label."
    /// The head of the rates.
    public static let soFar: AppWords = "So far"
    /// The first row of the rates.
    public static let allPassesChecked: AppWords = "All passed runs you checked"
    /// The built-in check's row.
    public static let builtInCheck: AppWords = "The built-in check"
    /// The same.
    public static let builtInCheckShows: AppWords = "Shows only that nothing obviously went wrong"
    /// How many labelled passes were wrong.
    public static func wrongOf(_ wrong: Int, _ labelled: Int) -> AppWords {
        "\(wrong) wrong of \(labelled)"
    }
    /// The range the true rate of wrong passes lies in.
    public static func likelyRange(_ low: AppWords, _ high: AppWords) -> AppWords {
        "Likely between " + low + " and " + high + " of its passes are wrong"
    }

    /// The page of past questions.
    public static let pastQuestionsTitle: AppWords = "Past questions"
    /// The same.
    public static let pastQuestionsLead: AppWords =
        "Every question Lamplighter asked you, newest first, and how it ended."
    /// Its two groups.
    public static let thisWeek: AppWords = "This week"
    /// The same.
    public static let earlier: AppWords = "Earlier"
    /// When nothing was ever asked.
    public static let noQuestions: AppWords = "Lamplighter has not asked you anything yet."
    /// Days inside a sentence.
    public static let todayInSentence: AppWords = "today"
    /// The same.
    public static let yesterdayInSentence: AppWords = "yesterday"
    /// Before a weekday of the week before.
    public static let last: AppWords = "last"

    /// The words VoiceOver says for the control that stops a running card.
    public static let stop: AppWords = "Stop"

    /// The head of what can wait and is in no folder.
    static let other: AppWords = "Other"
    /// After a job's name, when its run failed: "Bills reminder failed".
    static let jobFailed: AppWords = " failed"
    /// A chat's run that failed.
    static let runFailed: AppWords = "Something went wrong in a chat"
    /// A job no name is known of.
    static let aJob: AppWords = "A job"
    /// After a job's name, when its run said it couldn't do its work.
    static let jobUnfinished: AppWords = " couldn't finish"
    /// A run whose check could not say.
    static let checkTheResult: AppWords = "Check this result yourself"
    /// Why.
    static let couldNotTell: AppWords = "Lamplighter couldn't tell whether it's right"
    /// A suggested change that finished its trial.
    static let lookAtChange: AppWords = "Look at a change Lamplighter suggests"
    /// A fact held until the owner says it may be used.
    static let keepFact: AppWords = "Keep this fact?"
    /// Before a connection's name, when its tools changed.
    static let lookAt: AppWords = "Look at "
    /// Before a connection's name, when its sign-in ends.
    static let signInTo: AppWords = "Sign in to "
    /// After it.
    static let again: AppWords = " again"
    /// Why a connection's tools are not used.
    static let heldBackWhy: AppWords = "Its tools changed, so nothing uses it until you've looked"
    /// A sign-in that ended.
    static let signInEnded: AppWords = "Chats and jobs can't use it until you do"
    /// When the app knows the name of nothing that waits for a sign-in.
    static func workWaits(_ count: Int) -> AppWords {
        count == 1 ? "A chat is waiting" : countWords(count) + " chats are waiting"
    }
    /// After the one chat or job that waits for a sign-in.
    static let isWaiting: AppWords = " is waiting"
    /// After more than one.
    static let areWaiting: AppWords = " are waiting"
    /// Before the last of what waits.
    static let and: AppWords = " and "
    /// Between the names before it.
    static let comma: AppWords = ", "
    /// After the names, how many more wait.
    static func more(_ count: Int) -> AppWords { countWords(count) + " more" }
    /// Before when a sign-in ends.
    static let signInEnds: AppWords = "The sign-in ends "
    /// A message kept in safe mode.
    static let messageKept: AppWords = "Your message waits for safe mode to end"

    /// Before a job's name, as who asks.
    static let fromJob: AppWords = "Job: "
    /// Before a chat's name, as who asks.
    static let fromChat: AppWords = "Chat: "
    /// Who asks, when it is none of the two.
    static let memory: AppWords = "Memory"
    /// The same.
    static let improvement: AppWords = "Improvement"
    /// The same.
    static let connection: AppWords = "Connection"
    /// The same, for a chat that is not known.
    static let aChat: AppWords = "Chat"
    /// Before when it began to wait.
    static let since: AppWords = ", since "
    /// Before when a thing put off returns: "Back tomorrow at 9:00 AM".
    static let back: AppWords = "Back "

    /// A row's button, to a question's card.
    static let answer: AppWords = "Answer"
    /// The same, to a run's result or a chat.
    static let open: AppWords = "Open"
    /// The same, to a page that shows what changed.
    static let look: AppWords = "Look"
    /// The same, to a connection's sign-in.
    static let signIn: AppWords = "Sign in"

    /// Puts a thing off until tomorrow morning.
    public static let later: AppWords = "Later"
    /// Brings back now a thing that was put off.
    public static let bringBack: AppWords = "Bring back"
    /// Goes through Today one by one.
    public static let oneAtATime: AppWords = "One at a time"
    /// The page when nothing is stopped or due.
    public static let nothingToday: AppWords = "Nothing needs you today"
    /// Before when the next job runs, under it.
    public static let nextJobRuns: AppWords = "The next job runs "
    /// The folded line of what is not urgent.
    public static let canWait: AppWords = "Can wait"
    /// Under it.
    public static let canWaitWhy: AppWords = "Nothing is stopped and nothing is due today"
    /// The folded line of what is done.
    public static let finished: AppWords = "Finished"
    /// Under it: how far back it goes.
    public static let sinceYesterday: AppWords = "Since yesterday"
    /// The same, once earlier days are read.
    public static func sinceDays(_ days: Int) -> AppWords { "The last \(days) days" }
    /// How many times jobs ran.
    public static func jobRuns(_ count: Int) -> AppWords {
        countWords(count) + (count == 1 ? " job run" : " job runs")
    }
    /// The link to what each of them found.
    public static let whatJobsFound: AppWords = "See what each found"
    /// Reads one more day of what finished.
    public static let showEarlier: AppWords = "Show an earlier day"
    /// Shows the rows of Today past the first five.
    public static func showMore(_ count: Int) -> AppWords { "Show \(count) more" }
    /// Where the owner is in Today: "2 of 5".
    public static func placeOf(_ place: Int, _ count: Int) -> AppWords { "\(place) of \(count)" }
    /// Before the title of the one after it.
    public static let next: AppWords = "Next: "
    /// Takes a run off the list, once the owner has seen it.
    public static let done: AppWords = "Done"
    /// Under the link to the past questions, in the permissions.
    public static let pastQuestionsLink: AppWords = "What Lamplighter asked you, and how it ended"
    /// The link to the weekly check of passed runs, in the developer settings.
    public static let auditTitle: AppWords = "Check 10 passed runs"
    /// Under it.
    public static let auditLink: AppWords = "Say each week whether they were in fact right"
}
