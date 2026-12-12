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
    /// Over what is wrong with the jobs file.
    public static let jobsFileProblem: AppWords =
        "The jobs file did not load. The jobs below are from its last good read, and stay in force."
    /// Where the message of a failed read came from, should it be from
    /// outside.
    public static let fromTheService: AppWords = "From the service"
    /// Where the jobs file's problem came from, should it be from outside.
    public static let jobsFile: AppWords = "From the jobs file"
}
