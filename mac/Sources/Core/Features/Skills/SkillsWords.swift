// The skills and improvement area's own words: the words of its values and of its states
// that the shared wording does not have. A value the app does not know is shown as its
// own text in mono, as every table does.

import LinkRecords
import Words

/// The skills and improvement area's words.
public enum SkillsWords {
    /// The page "Skills", and the way back to it.
    public static let skills: AppWords = "Skills"
    /// What the page "Skills" says under its title.
    public static let skillsLead: AppWords =
        "Short instructions Lamplighter follows for one kind of task. It picks one up by itself when a task fits. To ask for one by name, type / in any chat."
    /// The page "Improvement", and the row that opens it.
    public static let improvement: AppWords = "Improvement"
    /// The line of the row that opens "Improvement".
    public static let improvementRow: AppWords =
        "Every change Lamplighter has made to itself, the evidence for each, and going back"
    /// What the page "Improvement" says under its title.
    public static let improvementLead: AppWords =
        "Lamplighter can suggest a change to itself, most often a skill. A change stays only if the evidence holds, and you have the last word."
    /// The group of the changes being tried.
    public static let beingTried: AppWords = "Being tried"
    /// The group of the changes that ended.
    public static let changesSoFar: AppWords = "Changes so far"
    /// The group of the limits.
    public static let limitsThisMonth: AppWords = "Limits on trials this month"
    /// The group of the wait.
    public static let puttingInUse: AppWords = "Putting changes in use"
    /// The group of the rows that open the versions and the experiments.
    public static let theEvidence: AppWords = "The evidence"
    /// The wait's row.
    public static let putInUseByTheWait: AppWords = "Put in use by the wait"
    /// The page of versions, and the row that opens it.
    public static let versions: AppWords = "Versions"
    /// The line of the row that opens the versions.
    public static let versionsRow: AppWords =
        "Every stored set-up of Lamplighter, and what differs between two"
    /// The page of experiments, and the row that opens it.
    public static let experiments: AppWords = "Experiments"
    /// The line of the row that opens the experiments.
    public static let experimentsRow: AppWords =
        "Two versions or two models on the same tasks, and every result so far"
    /// The press that opens a change.
    public static let look: AppWords = "Look"
    /// The press that goes back from the version in use.
    public static let goBack: AppWords = "Go back"
    /// The same press on the page of versions, as the canvas words it.
    public static let goBackWithTouchID: AppWords = "Go back, with Touch ID"
    /// The press that changes a limit.
    public static let change: AppWords = "Change"
    /// The press that saves a form.
    public static let save: AppWords = "Save"
    /// The press that leaves a form unsaved.
    public static let cancel: AppWords = "Cancel"
    /// The field for the month's hours on this Mac.
    public static let hoursAMonth: AppWords = "Hours a month"
    /// What the field of hours takes.
    public static let hoursRule: AppWords = "A whole number of hours, from 1."
    /// What the page of versions says under its title.
    public static let versionsLead: AppWords =
        "A version is one complete, stored set-up of how Lamplighter behaves: its instructions, skills, models and rules. The code calls it a config. Its name is worked out from its contents, so it is the same on any Mac."
    /// The row of the owner's draft.
    public static let yourDraft: AppWords = "Your draft"
    /// What the draft's row says.
    public static let yourDraftRow: AppWords =
        "Your own edits to the settings and instructions. They differ from the version in use."
    /// The press that puts the draft in use.
    public static let putIntoUse: AppWords = "Put into use"
    /// The version in use, at the right of its row.
    public static let inUse: AppWords = "In use"
    /// The draft, as a side of a comparison.
    public static let draft: AppWords = "Your draft"
    /// The words around the two versions compared.
    public static let whatDiffers: AppWords = "What differs between"
    /// Between the two versions compared.
    public static let and: AppWords = "and"
    /// Two versions with nothing between them.
    public static let nothingDiffers: AppWords = "Nothing differs between these two."
    /// A part where the second allows what the first did not.
    public static let loosens: AppWords = "The second allows something the first did not."
    /// What the page of experiments says under its title.
    public static let experimentsLead: AppWords =
        "Every run on the practice tasks and every decision, in the order it happened. The list only grows. This is the evidence a change is kept on."
    /// Under the book of experiments.
    public static let experimentsFoot: AppWords =
        "The rule that decides is fixed before a run. A change that does nothing is kept about once in twenty."
    /// An opened experiment that changed no task.
    public static let noTaskChanged: AppWords = "No task's result changed."
    /// A task's result before and after.
    public static let before: AppWords = "Before"
    /// A task's result after.
    public static let after: AppWords = "after"
    /// A promotion that waits for the owner, beside its dot.
    public static let waitsForYou: AppWords = "Waits for you"

    /// Who wrote a skill, as the right of its row on "Skills" says it.
    public static let author = WordTable<SkillAuthor>([
        .you: "Yours",
        .lamplighter: "By Lamplighter",
    ])

    /// Where a skill stands, as the right of its row says it when it is not
    /// simply in use.
    public static let skillState = WordTable<SkillState>([
        .inUse: "In use",
        .suggested: "Suggested",
        .onTrial: "Being tried",
        .waiting: "Waits for you",
        .leftOut: "Left out",
    ])

    /// Where a candidate stands, as the right of its row says it.
    public static let candidateStage = WordTable<CandidateStage>([
        .suggested: "Suggested",
        .gatePassed: "Passed the gate",
        .shadow: "In rehearsal",
        .share: "On a share of jobs",
        .promoted: "In use",
        .withdrawn: "Withdrawn",
        .reverted: "Gone back from",
    ])

    /// What kind of thing a change is to, as a candidate's title begins.
    public static let surface = WordTable<Surface>([
        .skill: "A skill",
        .toolDescription: "A tool's wording",
        .instructions: "The standing instructions",
        .settings: "A setting",
    ])

    /// The gate's outcome in the book of experiments.
    public static let experimentOutcome: [String: AppWords] = [
        "keep": "Kept by the gate",
        "reject": "Rejected by the gate",
        "inconclusive": "Not clear",
    ]

    /// Why a stage of a trial was not within its limits, or why a candidate
    /// was withdrawn by the rollout: the report's own reasons.
    public static let stageWhy: [String: AppWords] = [
        "failed": "a run failed",
        "denied": "an action was refused",
        "limit": "it reached a limit",
        "cost": "it cost more than the runs it was tried beside",
        "worse": "its runs did worse",
        "too_few_runs": "too few runs to tell",
    ]

    /// What approved a move, as the history says it.
    public static let approvedBy: [String: AppWords] = [
        "you": "Promoted by you",
        "wait": "Put in use by the wait",
        "rule": "Put in use by a rule",
    ]

    /// A word from one of the tables of plain strings above: its words, or
    /// for a value the app does not know, its own text in mono.
    public static func shown(_ value: String, in table: [String: AppWords]) -> ShownValue {
        if let known = table[value] { return .words(known) }
        return .notKnown(RecordText(value, look: .mono))
    }
}
