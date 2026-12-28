// The words of the usage page and of its limits' page.

import LinkRecords
import Words

/// The usage page's words.
public enum SetUsageWords {
    /// The page's title.
    public static let title: AppWords = "Usage"
    /// The days the page opens on.
    public static let lastDays: AppWords = "Last 7 days"
    /// The owner's day.
    public static let today: AppWords = "Today"
    /// The arrows beside the days.
    public static let earlier: AppWords = "Earlier"
    /// The other one.
    public static let later: AppWords = "Later"
    /// Beside what the days cost.
    public static func ofWork(_ time: AppWords) -> AppWords { time + " of work" }
    /// Beside how long the work took, where no money is shown.
    public static let workHere: AppWords = "of work, all on this Mac"
    /// Shows the days of every bar again.
    public static func showEveryDay(_ count: Int) -> AppWords { "Show all \(count) days" }
    /// Shows every row.
    public static func showAll(_ count: Int) -> AppWords { "Show all \(countWords(count))" }
    /// Over the costs.
    public static let cost: AppWords = "Cost"
    /// Over the times.
    public static let time: AppWords = "Time"
    /// In place of the rows, on days nothing was used.
    public static let nothing: AppWords = "Nothing used"

    /// What the list is by.
    public static func by(_ list: UsageList) -> AppWords {
        switch list {
        case .things: "By chat and job"
        case .folders: "By folder"
        case .models: "By model"
        }
    }

    /// A row's name, where what it is of has none.
    static func name(_ kind: UseKind) -> AppWords {
        switch kind {
        case .chat: "A chat"
        case .job: "A job"
        case .folder: "A folder"
        case .noFolder: "No folder"
        case .jobs: "Jobs"
        case .comments: "Comments on artifacts"
        case .deletedChats: "Deleted chats and comments"
        case .deletedJobs: "Deleted jobs"
        case .model: "A model"
        default: "Other"
        }
    }

    /// The calendar, for VoiceOver, and its arrows.
    public static let monthBefore: AppWords = "The month before"
    /// The other one.
    public static let monthAfter: AppWords = "The month after"
    /// Over the days of a week, from Sunday.
    public static let weekdays: [AppWords] = ["S", "M", "T", "W", "T", "F", "S"]
    /// Between the first and the last day.
    public static let to: AppWords = "to"

    /// The control that opens the filter.
    public static let filter: AppWords = "Filter"
    /// In its empty field.
    public static let find: AppWords = "Find a chat, job, folder or model"
    /// Over the chats and jobs found.
    public static let things: AppWords = "Chats and jobs"
    /// Over the folders.
    public static let folders: AppWords = "Folders"
    /// Over the models.
    public static let models: AppWords = "Models"
    /// In place of the list, where nothing fits the name typed.
    public static let noneFound: AppWords = "Nothing found"
    /// Counts everything again.
    public static let clear: AppWords = "Clear"

    /// The row that opens the limits, and their page's title.
    public static let limits: AppWords = "Limits"
    /// How many limits are set.
    static func limitsSet(_ count: Int) -> AppWords {
        count == 0 ? "None" : "\(countWords(count)) set"
    }
    /// The group of the limits on a day.
    public static let dayLimits: AppWords = "In a day"
    /// The group of the limits on one run.
    public static let runLimits: AppWords = "In one run"
    /// No limit is set.
    public static let noLimit: AppWords = "No limit"

    /// A limit as it stands.
    static func limit(_ value: Int?, of limit: SetUsageLimit) -> AppWords {
        guard let value else { return noLimit }
        if limit.isMoney { return moneyWords(value) }
        guard limit == .runSeconds else { return countWords(value) }
        return value % 60 == 0
            ? "\(countWords(value / 60)) min" : UseWords.time(ms: value * 1_000)
    }

    /// A limit's name on its row.
    public static func name(_ limit: SetUsageLimit) -> AppWords {
        switch limit {
        case .dayCost, .runCost: "Spend"
        case .dayRuns: "Runs"
        case .runSeconds: "Time"
        case .runSteps: "Steps"
        }
    }

    /// A limit's name as VoiceOver says it, where no group's label is seen.
    public static func nameSaid(_ limit: SetUsageLimit) -> AppWords {
        switch limit {
        case .dayCost: "Spend in a day"
        case .dayRuns: "Runs in a day"
        case .runCost: "Spend in one run"
        case .runSeconds: "Minutes in one run"
        case .runSteps: "Steps in one run"
        }
    }

    /// Beside a limit's field, where a bare number doesn't say its unit.
    public static func unit(_ limit: SetUsageLimit) -> AppWords? {
        limit == .runSeconds ? "min" : nil
    }

    /// Under a field whose text is no value for its limit.
    public static func notAValue(_ limit: SetUsageLimit) -> AppWords {
        let most = SetUsageTyped.most(limit)
        return limit.isMoney
            ? "Type an amount from $0.01 to $\(countWords(most))"
            : "Type a whole number from 1 to \(countWords(most))"
    }
}
