// The words of the pages about what is past: the questions Lamplighter asked,
// and the weekly check of runs that passed.

import LinkRecords
import Words

/// The words of the pages about what is past.
public enum LookingBackWords {
    /// In place of a chat's name while it has no words to go by.
    public static let unnamed: AppWords = "A chat with no words yet"
    /// The question the owner answers once for a run, for the audit.
    public static let wasItRight: AppWords = "Was it right?"
    /// Its answers.
    public static let right: AppWords = "Right"
    /// The same.
    public static let wrong: AppWords = "Wrong"
    /// A due time whose run asked the owner and waits.
    public static let waitingForYou: AppWords = "Waiting for your answer"
    /// Before the time of a run of today.
    public static let today: AppWords = "Today"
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
    /// Under the link to the past questions, in the permissions.
    public static let pastQuestionsLink: AppWords = "What Lamplighter asked you, and how it ended"
    /// The link to the weekly check of passed runs, in the developer settings.
    public static let auditTitle: AppWords = "Check 10 passed runs"
    /// Under it.
    public static let auditLink: AppWords = "Say each week whether they were in fact right"
    /// A sampled run that turns out not to have passed.
    static let notPassed: AppWords = "Not passed"
}
