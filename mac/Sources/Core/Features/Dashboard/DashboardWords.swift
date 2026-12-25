// The app's words on the dashboard.

import Words

/// The dashboard's words.
public enum DashboardWords {
    /// The page's name, on its head, in the side menu and as the way to it.
    public static let title: AppWords = "Dashboard"
    /// What the switch between its views is, for VoiceOver.
    public static let views: AppWords = "What to show"

    /// A view's name on the switch.
    public static func name(of view: DashboardView) -> AppWords {
        switch view {
        case .jobs: "Jobs"
        case .skills: "Skills"
        case .memory: "Memory"
        }
    }

    /// Over the jobs' tiles.
    public static let jobsHeading: AppWords = "The latest from your jobs"
    /// In a tile whose job has found nothing yet.
    public static let nothingFound: AppWords = "Nothing found yet"
    /// In the tile of a job that found something, and hasn't managed to since.
    public static let failedSince: AppWords = "Its newest run didn't finish"
    /// In the tile of a paused job.
    public static let paused: AppWords = "Paused"
    /// In place of tiles when there is no job.
    public static let noJobs: AppWords = "No jobs yet."

    /// Over the skills and the facts the owner may want to change.
    public static let toCheck: AppWords = "To check"
    /// In place of them when there are none.
    public static let nothingToCheck: AppWords = "Nothing to check right now."
    /// Over the list of what was used last.
    public static let skillsLately: AppWords = "Used lately"
    /// The same, for facts.
    public static let factsLately: AppWords = "Looked up lately"
    /// In place of that list when it is empty.
    public static let noneUsed: AppWords = "Nothing yet."

    /// Why a skill is there: only the owner's own messages ever picked it.
    public static let onlyByName: AppWords = "It has only been used when you asked for it by name."
    /// Why a skill is there: no run has loaded it for a month.
    public static let notUsedInAMonth: AppWords = "It hasn't been used in the last month."
    /// Opens the skill.
    public static let look: AppWords = "Look"
    /// Opens the fact, where it can be changed or forgotten.
    public static let change: AppWords = "Change"
}
