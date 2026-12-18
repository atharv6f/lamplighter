// The usage page's words, as the canvas writes them on "SetUsage" and
// "SetUsageLocal", and the app's own for the counts the canvas does not
// draw: calls with no price, and runs that moved up.

import LinkRecords
import Words

/// The usage page's words.
public enum SetUsageWords {
    /// The page's title.
    public static let title: AppWords = "Usage"
    /// After today's spend.
    public static func ofSpend(_ cap: Money) -> AppWords { "of \(moneyWords(cap)) today" }
    /// After today's runs.
    public static func ofRuns(_ cap: Int) -> AppWords { "of \(countWords(cap)) runs today" }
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
    public static let noPriceDetail: AppWords =
        "The model on this Mac costs nothing per use, so there is no spend to show and none "
        + "to cap."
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
    /// The limits' group.
    public static let limits: AppWords = "Limits"
    /// The spend cap's row.
    public static let spendInADay: AppWords = "Spend in a day"
    /// The runs cap's row.
    public static let runsInADay: AppWords = "Runs in a day"
    /// The run limits' row.
    public static let oneRun: AppWords = "One run"
    /// Its control.
    public static let change: AppWords = "Change"
    /// The form's fields.
    public static let steps: AppWords = "Steps"
    /// The form's fields.
    public static let minutes: AppWords = "Minutes"
    /// The form's fields.
    public static let tokens: AppWords = "Tokens"
    /// The form's fields.
    public static let dollars: AppWords = "Dollars"
    /// The form's control.
    public static let save: AppWords = "Save"
    /// Under a field that is not a value.
    public static let notAValue: AppWords =
        "Type a whole number, or dollars and cents such as 3.00."
    /// Under the limits.
    public static let note: AppWords =
        "At a limit, a run stops before its next model call and says why."
    /// Under the limits on the page with no money.
    public static let localNote: AppWords =
        "At a limit, a run stops before its next model call and says why. Limits on money "
        + "show here once a paid model is set up."

    /// What stops a run: time and money with a paid model, steps and time
    /// without one, and the same for a coding run when coding is set up.
    public static func oneRun(_ limits: RunLimits, coding: RunLimits?, local: Bool) -> AppWords {
        let first: AppWords = "A chore or a job stops after \(stops(limits, local: local))."
        guard let coding else { return first }
        return first + " A coding run after \(stops(coding, local: local))."
    }

    private static func stops(_ limits: RunLimits, local: Bool) -> AppWords {
        local
            ? "\(countWords(limits.steps)) steps or \(duration(limits.seconds))"
            : "\(duration(limits.seconds)) or \(moneyWords(limits.cost))"
    }

    /// Whole minutes as "20 minutes", and anything else in seconds.
    private static func duration(_ seconds: Int) -> AppWords {
        guard seconds % 60 == 0 else { return "\(countWords(seconds)) seconds" }
        return seconds == 60 ? "1 minute" : "\(countWords(seconds / 60)) minutes"
    }
}
