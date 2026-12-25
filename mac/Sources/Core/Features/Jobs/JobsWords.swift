// The jobs area's own words: the words of its values and of its states
// that the shared wording does not have.

import Words

/// The jobs area's words.
public enum JobsWords {
    /// The list's title, and the side menu's place.
    public static let jobs: AppWords = "Jobs"
    /// The one action on the list.
    public static let newJob: AppWords = "New job"
    /// The list with no job and no draft in it.
    public static let noJobs: AppWords =
        "No jobs yet. New job opens a chat: say what you want done and when, and Lamplighter proposes the job."
    /// Before the time it is now on the timeline, for VoiceOver.
    public static let now: AppWords = "Now"
    /// The switch between the page's two views, for VoiceOver.
    public static let view: AppWords = "View"
    /// The view of what ran today and what is to come.
    public static let timeline: AppWords = "Timeline"
    /// Before the jobs that use a skill or an account.
    public static let usedBy: AppWords = "Used by"
    /// Before the skill a job works by, on its page and on its form.
    public static let skill: AppWords = "Skill"
    /// Before the chat a job was set up in.
    public static let setUpIn: AppWords = "Set up in"
    /// The view of each job's week.
    public static let week: AppWords = "Week"
    /// The week with no job that ran or is to run in it.
    public static let nothingThisWeek: AppWords = "No job runs this week."
    /// Over the jobs with nothing to come: paused, or past their one time.
    public static let resting: AppWords = "Not coming up"
    /// Over the jobs the owner filled in and has not saved.
    public static let notSaved: AppWords = "Not saved yet"
    /// Over what is wrong with the jobs file.
    public static let jobsFileProblem: AppWords =
        "The jobs file did not load. The jobs below are from its last good read, and stay in force."
    /// Where the message of a failed read came from, should it be from
    /// outside.
    public static let fromTheService: AppWords = "From the service"
    /// Where the jobs file's problem came from, should it be from outside.
    public static let jobsFile: AppWords = "From the jobs file"
    /// Where a text in a job's page came from, should it be from outside.
    public static let fromOutside: AppWords = "From outside"
    /// The link that runs a job once now.
    public static let runNow: AppWords = "Run now"
    /// In that link's place until the run is at work.
    public static let starting: AppWords = "Starting now"
    /// The button that stops a job's run at work.
    public static let stop: AppWords = "Stop"
    /// After a job's name, what its switch does, for VoiceOver.
    public static let runsOnSchedule: AppWords = " runs on its schedule"
    /// The button that opens a job's settings.
    public static let edit: AppWords = "Edit"
    /// The arrow back on a job's result, for VoiceOver.
    public static let resultBefore: AppWords = "The result before"
    /// The arrow on to a newer one.
    public static let resultAfter: AppWords = "The result after"
    /// What the date on a job's result opens, for VoiceOver.
    public static let allResults: AppWords = "Shows every result"
    /// The link from a job's result to the chat of its run.
    public static let openItsChat: AppWords = "Open its chat"
    /// In the box at the foot of the page of jobs.
    public static let sayAJob: AppWords = "New job: what should happen, and when?"
    /// In the box at the foot of a job's page, while it shows a result.
    public static let askAboutTheResult: AppWords = "Ask about this result, or change the job"
    /// In the same box, while the page shows no result to ask about.
    public static let askAboutTheJob: AppWords = "Ask about this job, or change it"
    /// A result whose chat holds no reply of its run.
    public static let noReplyHere: AppWords = "This run left no reply here."
    /// A job that waits, while its question is not at hand.
    public static let waits: AppWords = "It waits for your answer."
    /// A job with no run yet.
    public static let noRunsYet: AppWords = "No runs yet."
    /// The link that reads more of a job's runs.
    public static let earlierRuns: AppWords = "Earlier runs"
    /// Over a drafted job's check, shown whole.
    public static let itsCheck: AppWords = "Its check"
    /// Over a drafted job's first-look script, shown whole.
    public static let itsFirstLook: AppWords = "What it looks at first"
    /// Sends a failed run once more.
    public static let runItAgain: AppWords = "Run it again"
    /// Over the reply of a run that failed.
    public static let replyMarkedFailed: AppWords = "The reply, marked as failed"
    /// The box around that reply says whose words they are.
    public static let checkDidNotAccept: AppWords =
        "The model's words. The check did not accept them"
    /// Under a text on a job's card whose rest could not be read.
    public static let restNotRead: AppWords = "The rest could not be read."
    /// Under a text on a job's card while its rest is read.
    public static let readingTheRest: AppWords = "Reading the rest"
    /// By a job's card: opens a new job's form filled in from the proposal.
    public static let changeTheDetails: AppWords = "Change the details first"
    /// Why a new job's form cannot be drafted yet: its name has no letter or
    /// digit to make its id from.
    public static let nameItFirst: AppWords =
        "Give the job a name with a letter or a digit in it first."
    /// Why the form cannot be drafted yet: nothing says what to do.
    public static let writeWhatToDoFirst: AppWords = "Write what the job should do first."
    /// Why the form cannot be drafted yet: a time such as "25:99".
    public static let aTimeIsNotOnAClock: AppWords = "One of the times is not a time of day."
    /// Why a draft cannot be set up: the service sent no check with it.
    public static let noCheckToRead: AppWords =
        "The draft came with no check to read, so it cannot be set up."
    /// On the review of a job that no fair check could be drafted for.
    public static let noFairCheck: AppWords =
        "No good check could be drafted, so its runs won't be checked."
    /// Why a change left earlier can't be saved: the job isn't the one it
    /// was made from any more.
    public static let jobChangedSince: AppWords =
        "The job changed after this. Go back to the form and save it again."
    /// On a job's page: a change was drafted and is not in force.
    public static let changeWaiting: AppWords = "You have a change that isn't saved."
    /// Opens that change where it can be saved.
    public static let openTheChange: AppWords = "Open"
    /// Why a draft cannot be set up yet: part of a text is still unread.
    public static let readItAllFirst: AppWords =
        "Read every text of the draft to its end first. Show all of it opens the rest."
}
