// The activity area's own words: the words of its values and of its states
// that the shared wording does not have.

import LinkRecords
import Words

/// The activity area's words.
public enum ActivityWords {
    /// The page's title, which is also its place in the side menu.
    public static let title: AppWords = "Activity"

    /// The board's columns, left to right, as their heads say them.
    public static let column = [
        ActivityColumnKind.upNext: "Up next" as AppWords,
        .running: "Running",
        .needsYou: "Needs you",
        .done: "Done",
        .didNotRun: "Didn't run",
    ]

    /// Up next's foot, to the day hour by hour.
    public static let upNextFoot: AppWords = "The whole day"
    /// Needs you's foot, to the questions already answered or closed.
    public static let needsYouFoot: AppWords = "Past questions"
    /// Done's foot, to the weekly check of passed runs.
    public static let doneFoot: AppWords = "Check 10 passed runs"
    /// Didn't run's foot, to the week's times that did not run.
    public static let didNotRunFoot: AppWords = "This week"
    /// In place of the board while it is being read.
    public static let readingBoard: AppWords = "Reading the board"
    /// Above Needs you alone, while the service offers no jobs.
    public static let withoutJobs: AppWords =
        "Lamplighter on this Mac does not offer jobs yet, so this shows only what needs you."

    /// The flag on a pass that is worth a second look.
    public static let secondLook: AppWords = "Worth a second look"
    /// Why, under the flag.
    public static let secondLookReason = WordTable<SecondLookReason>([
        .afterRepair: "Passed after a repair", .ranLate: "Ran late",
        .movedUp: "Moved to a larger model", .nearLimit: "Close to a limit",
        .stepRefused: "A step was refused", .flaggedText: "Read flagged text",
        .firstAfterChange: "First run since a change", .unlikeUsual: "Unlike its usual runs",
    ])

    /// What a session is, on a card's foot.
    public static let sessionKind = WordTable<SessionKind>([
        .chat: "Chat", .coding: "Chat", .review: "Chat", .job: "Job", .helper: "Helper",
        .service: "Lamplighter",
    ])

    /// What a thing that needs the owner is, on its card's foot, when no
    /// session or job says it.
    public static let attentionKind = WordTable<AttentionKind>([
        .question: "Question", .failedRun: "Run", .unfinishedRun: "Run", .uncheckedRun: "Run",
        .candidateReady: "Improvement",
        .heldFact: "Memory", .connectorHeldBack: "Connection", .signInEnding: "Connection",
        .keptMessage: "Chat",
    ])

    /// The card's title when nothing names what it is about.
    public static let unnamed: AppWords = "A chat with no words yet"

    /// The title of a thing that needs the owner when no job, chat or
    /// connector names it.
    public static let attentionTitle: [AttentionKind: AppWords] = [
        .question: "A question", .failedRun: "A run that failed",
        .unfinishedRun: "A run that couldn't finish",
        .uncheckedRun: "A run that was not checked", .candidateReady: "A change to try",
        .heldFact: "A fact to keep", .keptMessage: "A kept message",
    ]
    /// The same, for a kind this app does not know.
    public static let somethingWaits: AppWords = "Something waits for you"

    /// What a job's card is, on its foot.
    public static let job: AppWords = "Job"
    /// The same, for a private job.
    public static let privateJob: AppWords = "Job, private"
    /// The same, for a rehearsal of a job.
    public static let rehearsal: AppWords = "Rehearsal"
    /// After a chat's kind, when the chat is private.
    public static let privateMark: AppWords = ", private"

    /// What a due time the owner skipped says after its time.
    public static let skippedByYou: AppWords = "Skipped by you"
    /// The head of a due time's drawer: "Up next, at 15:00".
    public static let upNext: AppWords = "Up next"

    /// Where a job's result goes.
    public static let replyPlace = WordTable<Place>([
        .mac: "On this Mac", .phone: "On your phone",
    ])
    /// The names of the drawer's rows.
    public static let modeName: AppWords = "Mode"
    /// The same.
    public static let repliesName: AppWords = "Replies"
    /// The acts on a job that is due next.
    public static let runNow: AppWords = "Run now"
    /// The same.
    public static let skipThisOne: AppWords = "Skip this one"
    /// The same.
    public static let pause: AppWords = "Pause"
    /// The link at a drawer's foot to the job's own page.
    public static let openJob: AppWords = "Open the job"
    /// The same, to a chat's page.
    public static let openChat: AppWords = "Open the chat"
    /// The acts on a run that could not be checked.
    public static let markSeen: AppWords = "Mark as seen"
    /// The same.
    public static let runAgain: AppWords = "Run it again"
    /// The question the owner answers once for a run, for the audit.
    public static let wasItRight: AppWords = "Was it right?"
    /// Its answers.
    public static let right: AppWords = "Right"
    /// The same.
    public static let wrong: AppWords = "Wrong"
    /// Under the drawer of a failed run whose job was removed.
    public static let removedJobsRunNote: AppWords =
        "Its job was removed, so it cannot run again. Mark as seen takes it out of Needs you. "
        + "Opening it alone moves nothing."
    /// Under the drawer of a failed run.
    public static let failedNote: AppWords =
        "Mark as seen takes it out of Needs you. Run it again starts a new run. "
        + "Opening it alone moves nothing."
    /// What each act does to a run that could not be checked.
    public static let uncheckedNote: AppWords =
        "Mark as seen moves it to Done as \"Not checked. Seen by you\", never as passed. "
        + "Run it again starts a new run. A label counts in the audit. "
        + "Opening it alone moves nothing."
    /// What VoiceOver says for a drawer's close control.
    public static let closeDrawer: AppWords = "Close"
    /// The tooltip of that close control.
    public static let closeDrawerTip: AppWords = "Close this card. Escape does the same."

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

    /// How an occurrence of a job stood, at the head of its line.
    public static let occurrenceState = WordTable<OccurrenceState>([
        .running: "Running", .waiting: "Waiting for your answer", .ok: "Ran",
        .failed: "Failed", .deliveryFailed: "Reply not delivered", .refused: "Not run",
        .skipped: "Skipped", .expired: "Closed unanswered",
    ])

    /// How a due time stood, inside a row of the page of what did not run.
    public static let occurrenceStateInRow = WordTable<OccurrenceState>([
        .running: "running", .waiting: "waiting for your answer", .ok: "ran",
        .failed: "failed", .deliveryFailed: "reply not delivered", .refused: "not run",
        .skipped: "skipped", .expired: "closed unanswered",
    ])
    /// A due time that ran, when nothing more is known of its run.
    public static let ran: AppWords = "Ran"
    /// A due time whose run failed after its repairs: "Failed after 1
    /// repair", "Failed after 2 repairs".
    public static func failedAfter(_ repairs: Int) -> AppWords {
        "Failed after " + countWords(repairs) + (repairs == 1 ? " repair" : " repairs")
    }
    /// A due time whose run asked the owner and waits.
    public static let waitingForYou: AppWords = "Waiting for your answer"
    /// A due time whose run is at work now.
    public static let runningNow: AppWords = "Running"
    /// The line at now on the day hour by hour.
    public static let now: AppWords = "now"
    /// A due time that ran after its time.
    public static let ranLate: AppWords = "ran late"
    /// The title of the page of what did not run.
    public static let missedTitle: AppWords = "What didn't run"
    /// The line under it.
    public static let missedLead: AppWords =
        "Every time a job was due this week and did not run as planned, with the reason. "
        + "A job that is not listed ran on time."
    /// The labels of its two groups.
    public static let today: AppWords = "Today"
    /// The same.
    public static let earlierThisWeek: AppWords = "Earlier this week"
    /// The page when every job ran on time.
    public static let allRanOnTime: AppWords = "Every job ran as planned this week."
    /// The way back to the board.
    public static let backToActivity: AppWords = "Activity"
    /// After a job's name, as the title of the page of its question:
    /// "flat-rota is asking".
    public static let isAsking: AppWords = " is asking"

    /// Why an occurrence was skipped or not run, as a sentence. The reasons
    /// are the contract's known values; any other is shown as its own text.
    public static let occurrenceReason: [String: AppWords] = [
        "collapsed": "A later time ran in its place.",
        "overlap": "Its run before was still going.",
        "too_late": "It was past its catch-up time.",
        "nothing_new": "Nothing new. No run started.",
        "check_missing": "Its check could not be read.",
        "local_model_down": "The model on this Mac was not answering.",
        "connector_missing": "A connection it needs is missing.",
        "connector_held_back": "A connection it uses is held back.",
        "sign_in_needed": "A connection it uses needs you to sign in again.",
        "you": "You skipped it.",
    ]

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
}
