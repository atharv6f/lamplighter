// The usage page's words, as the canvas writes them on "SetUsage" and
// "SetUsageLocal", and the app's own for the counts the canvas does not
// draw: calls with no price, and runs that moved up.

import LinkRecords
import Words

/// The usage page's words.
public enum SetUsageWords {
    /// The page's title.
    public static let title: AppWords = "Usage"
    /// After today's spend: against the day's limit when there is one.
    public static func ofSpend(_ limit: Money?) -> AppWords {
        limit.map { "of \(moneyWords($0)) today" } ?? "today"
    }
    /// After today's runs.
    public static func ofRuns(_ limit: Int?) -> AppWords {
        limit.map { "of \(countWords($0)) runs today" } ?? "runs today"
    }
    /// Under a count.
    public static func resets(_ time: AppWords) -> AppWords { "Starts again at \(time)" }
    /// Today's calls with no price.
    public static func unpriced(_ count: Int) -> AppWords {
        count == 1
            ? "1 call today had no price, and is in no sum."
            : "\(countWords(count)) calls today had no price, and are in no sum."
    }
    /// The card in place of the spend on the page with no money.
    public static let noPrice: AppWords = "No price"
    /// Under it.
    public static let noPriceDetail: AppWords = "The model on this Mac costs nothing per use"
    /// The week's label.
    public static let lastDays: AppWords = "The last 7 days"
    /// Today's bar.
    public static let today: AppWords = "Today"
    /// The label over today's models.
    public static func whereItWent(_ spent: AppWords) -> AppWords {
        "Where today's \(spent) went"
    }
    /// Under the models, while runs moved up in these days.
    public static func movedUp(_ count: Int) -> AppWords {
        count == 1
            ? "1 run moved up to the paid model in these days."
            : "\(countWords(count)) runs moved up to the paid model in these days."
    }
    /// The group of the limits on a day.
    public static let dayLimits: AppWords = "Limits for a day"
    /// The group of the limits on one run.
    public static let runLimits: AppWords = "Limits for one run"
    /// In a limit's empty field.
    public static let noLimit: AppWords = "No limit"

    /// A limit's name on its row.
    public static func name(_ limit: SetUsageLimit) -> AppWords {
        switch limit {
        case .dayCost, .runCost: "Spend"
        case .dayRuns: "Runs"
        case .runSeconds: "Minutes"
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

    /// What a limit counts, where its name does not say.
    public static func detail(_ limit: SetUsageLimit) -> AppWords? {
        limit == .runSteps ? "One step is one call to the model" : nil
    }

    /// Under a field whose text is no value for its limit.
    public static func notAValue(_ limit: SetUsageLimit) -> AppWords {
        let most = SetUsageTyped.most(limit)
        return limit.isMoney
            ? "Type an amount from $0.01 to $\(countWords(most))"
            : "Type a whole number from 1 to \(countWords(most))"
    }
}
