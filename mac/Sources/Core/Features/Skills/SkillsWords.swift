// The skills and improvement area's own words: the words of its values and of its states
// that the shared wording does not have. A value the app does not know is shown as its
// own text in mono, as every table does.

import LinkRecords
import Words

/// The skills and improvement area's words.
public enum SkillsWords {
    /// The page "Skills", and the way back to it.
    public static let skills: AppWords = "Skills"
    /// The page "Skills" with no skill in it.
    public static let noSkills: AppWords =
        "No skills yet. Say in a chat how you like something done, and it can be saved as one."
    /// The list over the composer's heading.
    public static let useASkill: AppWords = "Use a skill"
    /// The list's foot.
    public static let pickFoot: AppWords =
        "Lamplighter also picks a skill by itself when a task fits."
    /// The link to "Skills", from the list and by a question's card.
    public static let allSkills: AppWords = "All skills"
    /// What the list says when no skill in use fits what was typed.
    public static let noSkillFits: AppWords = "No skill in use has that name."
    /// In the composer, before the skill picked for the next message.
    public static let pickedFor: AppWords = "Skill for this message:"
    /// Drops the skill picked.
    public static let dropPick: AppWords = "Don't use it"
    /// By the card of a question that saves a skill, besides "Write it
    /// yourself" and "All skills".
    public static let putInUseNow: AppWords = "Put it in use now, without a trial"
    /// Why that control is off on a live service.
    public static let keepItFirst: AppWords = "Keep it first, then put it in use from Skills"
    /// The page "Improvement".
    public static let improvement: AppWords = "Improvement"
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
    /// The first pick of a version to compare, as VoiceOver names it.
    public static let firstVersion: AppWords = "First version"
    /// The second pick of a version to compare, as VoiceOver names it.
    public static let secondVersion: AppWords = "Second version"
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
    /// The press that opens a skill's form.
    public static let edit: AppWords = "Edit"
    /// Why "Edit" is off on a skill whose whole text did not come.
    public static let onlyItsStartCame: AppWords =
        "Only the start of this skill came, and an edit starts from all of it."
    /// Before the skill's name, in the title of its form.
    public static let editTitle: AppWords = "Edit "
    /// The page of a skill written by hand.
    public static let writeTitle: AppWords = "Write a skill"
    /// The form's fields.
    public static let name: AppWords = "Name"
    /// The description's field.
    public static let description: AppWords = "Description"
    /// The instructions' field.
    public static let instructions: AppWords = "Instructions"
    /// Under a name that cannot change.
    public static let nameStays: AppWords =
        "The name stays. To rename a skill, make a new one and delete this one."
    /// Under a new skill's name.
    public static let nameRule: AppWords = "Small letters, digits and hyphens."
    /// The new name's field while it is empty.
    public static let namePrompt: AppWords = "For example: trip-plans"
    /// The words in the empty description field.
    public static let descriptionPrompt: AppWords = "For example: How to lay out a trip plan."
    /// The words in the empty instructions box.
    public static let instructionsPrompt: AppWords =
        "The steps Lamplighter follows when the skill fits, in your own words."
    /// Why "Save" is off when only the instructions are missing.
    public static let needsInstructions: AppWords = "A skill needs its instructions."
    /// Under the description.
    public static let descriptionRule: AppWords =
        "One line. Lamplighter reads it at every run to decide whether the skill fits."
    /// Under the presses of an edit.
    public static let editFoot: AppWords =
        "Saving puts your words in use from the next run, and keeps the earlier text so you can go back."
    /// Under the presses of a new skill.
    public static let writeFoot: AppWords =
        "For your own words. To add a skill someone else wrote, use its link or its file."
    /// The press that takes out the characters the owner cannot see.
    public static let removeThem: AppWords = "Remove them"
    /// The press that puts the earlier text of a skill back.
    public static let goBackToEarlier: AppWords = "Go back to the earlier text"
    /// What the box on a skill's page calls its field.
    public static let message: AppWords = "Message"
    /// The words in the box on a skill's page while it is empty.
    public static let usePrompt: AppWords = "Ask, or change this skill"
    /// What the round button sends.
    public static let send: AppWords = "Send"

    /// The press on "Skills" that opens the ways to add one, and their page.
    public static let newSkill: AppWords = "Add a skill"
    /// In the box at the foot of the page of skills, once it is emptied.
    public static let sayASkill: AppWords = "Ask, or say how you like something done"
    /// What that box opens with.
    public static let newSkillIs: AppWords = "New skill: "
    /// The link to the form for a skill written by hand.
    public static let writeItYourself: AppWords = "Write it yourself"

    /// How many characters in the form the owner cannot see.
    public static func unseen(_ count: Int) -> AppWords {
        count == 1
            ? "1 character here cannot be seen, and it would be saved with your words."
            : "\(countWords(count)) characters here cannot be seen, and they would be saved with your words."
    }

    /// Starts a suggestion's trial.
    public static let tryIt: AppWords = "Try it"
    /// Puts a suggestion in use that has no trial to go through.
    public static let putInUse: AppWords = "Put in use, with Touch ID"
    /// Puts a suggestion in use, as the canvas words it.
    public static let promote: AppWords = "Promote, with Touch ID"
    /// Puts a suggestion in use before the wait does, as the canvas words it.
    public static let promoteNow: AppWords = "Promote now, with Touch ID"
    /// Takes a suggestion out of its trial.
    public static let withdraw: AppWords = "Withdraw"
    /// A promotion that waits for the owner, beside its dot.
    public static let waitsForYou: AppWords = "Waits for you"

    /// Who wrote a skill's text, by each of its versions.
    public static let writtenBy = WordTable<SkillAuthor>([
        .you: "You",
        .lamplighter: "Lamplighter",
        .someoneElse: "Someone else",
    ])

    /// Where a skill stands when it isn't simply in use: on its card for the
    /// three that wait for the owner, and on the tile of one being tried.
    public static let skillState = WordTable<SkillState>([
        .inUse: "In use",
        .suggested: "Suggested. It hasn't been tried yet.",
        .onTrial: "Being tried",
        .waiting: "Its trial is done, and it needs your OK.",
        .leftOut: "It isn't in use, because its file breaks a rule.",
    ])

    /// On the card of a skill that text from outside may have shaped.
    public static let afterOutside: AppWords =
        "It was written after its chat read text from outside."

    /// Under a skill's name when no run has used it.
    public static let neverUsed: AppWords = "Not used yet"
    /// Under a skill's name when only jobs used it.
    public static let usedByJobs: AppWords = "Used by jobs, not in a chat yet"
    /// Before the names of the jobs that work by a skill.
    public static let usedByTheJobs: AppWords = "Jobs that use it:"

    /// Under a skill's name: "Used in 3 chats".
    public static func usedIn(chats: Int) -> AppWords {
        chats == 1 ? "Used in 1 chat" : "Used in " + countWords(chats) + " chats"
    }

    /// A skill that was turned off, on its tile.
    public static let off: AppWords = "Off"
    /// The switch on a skill's page.
    public static let useThisSkill: AppWords = "Use this skill"
    /// The menu on a skill's page.
    public static let more: AppWords = "More"
    /// The page of the texts a skill had before, and the press that opens it.
    public static let earlierVersions: AppWords = "Earlier versions"
    /// Why that press is off.
    public static let noEarlierVersion: AppWords = "There's no earlier version yet."
    /// What that page says under its title.
    public static let versionsOfOneLead: AppWords =
        "Open one to see what going back to it would change."
    /// Before who wrote a version.
    public static let by: AppWords = "by"
    /// The press that puts a version back.
    public static let goBackToThis: AppWords = "Go back to this one"

    /// Before the line of a skill someone else wrote, on its tile.
    public static let fromSomeoneElse: AppWords = "From someone else"
    /// Before the link or the file a skill came from.
    public static let from: AppWords = "From"
    /// Over what a skill someone else wrote can reach.
    public static let whatItCanReach: AppWords = "What it can reach"
    /// What it can reach, whichever skill it is.
    public static let reaches: AppWords =
        "Files you give it in a chat. Lamplighter asks you before a chat or a job that uses it opens a website or uses one of your accounts."
    /// When its texts name no website.
    public static let namesNoWebsite: AppWords = "It names no website."
    /// Before the websites its texts name.
    public static let namesWebsites: AppWords = "It names these websites:"
    /// Before the lines of it that have something installed.
    public static let asksToInstall: AppWords = "It asks for something to be installed:"
    /// Before the files that came with it and are not added.
    public static let leftOut: AppWords = "These came with it and won't be added:"
    /// Before the one line every chat is given about it.
    public static let toldEveryChat: AppWords =
        "Every chat reads this line, to know when to use it:"
    /// Over its instructions.
    public static let whatItSays: AppWords = "What it says"
    /// Under the start of its instructions.
    public static let onlyTheStart: AppWords = "This is only the start."
    /// Shows the whole of every text it holds.
    public static let readAllOfIt: AppWords = "Read all of it"
    /// Shows only the start again.
    public static let showLess: AppWords = "Show less"
    /// On the box around text someone else wrote.
    public static let someoneElseWrote: AppWords = "Someone else wrote this"
    /// The press that adds a skill.
    public static let add: AppWords = "Add"
    /// The press that leaves it out.
    public static let notNow: AppWords = "Not now"

    /// The first way to add a skill.
    public static let sayIt: AppWords = "Say it in your own words"
    /// Under it.
    public static let sayItDetail: AppWords =
        "How you like something done, and Lamplighter writes it up"
    /// The second way.
    public static let pasteALink: AppWords = "Paste a link"
    /// Under it.
    public static let pasteALinkDetail: AppWords = "From a site or GitHub"
    /// The third way.
    public static let pickAFile: AppWords = "Pick a file"
    /// Under it.
    public static let pickAFileDetail: AppWords = "A skill someone sent you"
    /// The field for a link.
    public static let link: AppWords = "Link"
    /// The field for a link while it is empty.
    public static let linkPrompt: AppWords = "For example: https://github.com/someone/skills"
    /// Under that field.
    public static let linkNote: AppWords =
        "You see what's in it first. Nothing is added until you say so."
    /// While the service reads a link or a file.
    public static let reading: AppWords = "Reading it"
    /// When no answer came to a look.
    public static let lookNotAnswered: AppWords = "Lamplighter didn't answer. Try again."
    /// When this Mac could not read a picked file.
    public static let fileNotRead: AppWords = "This file couldn't be read."

    /// The title over a skill that is refused.
    public static let cantBeAdded: AppWords = "This can't be added"
    /// What a refused skill asks for.
    public static let unsafe = WordTable<UnsafeSkill>([
        .runsDownload: "It would have a program fetched from the web and run.",
        .loadsLater:
            "It asks for more instructions from the web each time it's used, so you couldn't read them first.",
        .hidesText: "It has characters that don't show on a screen, so words can hide in it.",
    ])
    /// Before the file the line stands in.
    public static let theLineIn: AppWords = "The line, in"
    /// Under the line.
    public static let nothingKept: AppWords = "Nothing was run, and nothing was kept."
    /// The press that goes back to the three ways.
    public static let tryAnother: AppWords = "Try another"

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

    /// The gate's outcome, as an evidence row's word says it. "Kept by the
    /// gate" is how the gate names a pass on the canvas's "Experiments".
    public static let gateOutcome: [String: AppWords] = [
        "keep": "Passed",
        "reject": "Rejected by the gate",
        "inconclusive": "Not clear",
    ]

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
