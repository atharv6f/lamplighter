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
        "No jobs yet. Tell Lamplighter what it should look after, and it goes on by itself."
    /// Before the jobs that use a skill or an account.
    public static let usedBy: AppWords = "Used by"
    /// Before the skill a job works by, on its page and on its form.
    public static let skill: AppWords = "Skill"
    /// Over the jobs the owner filled in and has not saved.
    public static let notSaved: AppWords = "Not saved yet"
    /// Where the message of a failed read came from, should it be from
    /// outside.
    public static let fromTheService: AppWords = "From the service"
    /// Where a text in a job's page came from, should it be from outside.
    public static let fromOutside: AppWords = "From outside"
    /// The link that runs a job once now.
    public static let runNow: AppWords = "Run now"
    /// In that link's place until the run is at work.
    public static let starting: AppWords = "Starting now"
    /// There while everything is paused. Under "All jobs are paused."
    public static let startsOnceResumed: AppWords = "It runs once you resume all."
    /// The button that stops a job's run at work.
    public static let stop: AppWords = "Stop"
    /// The link from a job's result to the chat of its run.
    public static let openItsChat: AppWords = "Open its chat"
    /// Over the box in which the owner says what a new job is for, and in the
    /// box at the foot of the page of jobs.
    public static let whatToLookAfter: AppWords = "What should it look after?"
    /// On the card of a job with a result the owner has not opened.
    public static let new: AppWords = "New"
    /// Over the jobs that are over, which it opens.
    public static let finished: AppWords = "Finished"
    /// On the page of jobs and on a job's own while everything is paused.
    public static let allPaused: AppWords = "All jobs are paused."
    /// Lets everything go on.
    public static let resumeAll: AppWords = "Resume all"
    /// The dots at the top of a job's page, for VoiceOver.
    public static let moreAboutJob: AppWords = "More for this job"
    /// Opens what the job is told and may use, to change it.
    public static let change: AppWords = "Change"
    /// Puts the job back as it was before its last change.
    public static let undoTheLastChange: AppWords = "Undo the last change"
    /// Stops the job until the owner says so.
    public static let pause: AppWords = "Pause"
    /// Lets a paused job go on.
    public static let resume: AppWords = "Resume"
    /// Lets a job that is over go on.
    public static let startAgain: AppWords = "Start it again"
    /// Ends the job.
    public static let end: AppWords = "End"
    /// Under that, what it does.
    public static let endNote: AppWords = "Stops, and moves to Finished"
    /// Opens the chat the job was set up in.
    public static let openFirstChat: AppWords = "Open the first chat"
    /// Over what the job did, newest first.
    public static let doneLately: AppWords = "Done lately"
    /// Over what the job does next.
    public static let comingUp: AppWords = "Coming up"
    /// Where the page or sheet a job keeps up to date stood, once it is deleted.
    public static let keptIsGone: AppWords = "What it kept up to date was deleted."
    /// In the box at the foot of a job's page.
    public static let askOrTell: AppWords = "Ask, or tell it something"
    /// A result whose chat holds no reply of its run.
    public static let noReplyHere: AppWords = "This run left no reply here."
    /// A job that waits, while its question is not at hand.
    public static let waits: AppWords = "It waits for your answer."
    /// A job with no run yet.
    public static let noRunsYet: AppWords = "No runs yet."
    /// The link that reads more of a job's runs.
    public static let earlierRuns: AppWords = "Earlier runs"
    /// Over a job's check, shown whole.
    public static let itsCheck: AppWords = "Its check"
    /// Over a job's first-look script, shown whole.
    public static let itsFirstLook: AppWords = "What it looks at first"
    /// Sends a failed run once more.
    public static let runItAgain: AppWords = "Run it again"
    /// Over the reply of a run that failed.
    public static let replyMarkedFailed: AppWords = "The reply, marked as failed"
    /// The box around that reply says whose words they are.
    public static let checkDidNotAccept: AppWords =
        "The model's words. The check did not accept them"
    /// Before the model a job runs on, on its page and on its form.
    public static let runsOn: AppWords = "Runs on"
    /// Under a model just picked, while a run is at work.
    public static let fromTheNextRun: AppWords = "The run going on keeps the model it has."
    /// Under a model just picked, before the link that runs the job once now.
    public static let nextRunUsesIt: AppWords = "Its next run uses it."
    /// On a job's card, a text of which could not be read to its end.
    public static let restNotRead: AppWords = "The rest could not be read."
    /// On a job's card while the rest of a text is read.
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
    /// On a job's card: opens all of its words, its check and its script.
    public static let showTheFullText: AppWords = "Show the full text"
    /// Closes them again.
    public static let showLess: AppWords = "Show less"
    /// Over a job's words, under the lines of a change of them.
    public static let whatItIsTold: AppWords = "What it's told"
}
