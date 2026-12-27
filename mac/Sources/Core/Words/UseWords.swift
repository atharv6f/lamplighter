// The words of how much something took, wherever the app shows the owner's
// own use: in a chat's details, on the card of a count, on the Usage page.

import LinkRecords
import Words

/// The words of the owner's own use.
public enum UseWords {
    /// How long work took: "9 seconds", "2 min", "1 h 29 min". Part of a
    /// second is said as less than one, so what took any time never says 0.
    public static func time(ms: Int) -> AppWords {
        let seconds = (max(ms, 0) + 500) / 1_000
        if seconds == 0 { return ms > 0 ? "under 1 second" : "0 seconds" }
        if seconds < 60 { return seconds == 1 ? "1 second" : "\(seconds) seconds" }
        let minutes = (seconds + 30) / 60
        if minutes < 60 { return "\(minutes) min" }
        let left = minutes % 60
        return "\(countWords(minutes / 60)) h" + (left == 0 ? "" : " \(left) min")
    }

    /// What some work cost. Work that has no price costs nothing only on this
    /// Mac: elsewhere its cost isn't known, so a sum that leaves it out says
    /// so and is never shown as nothing. No work at all is $0.00, not free.
    public static func cost(_ took: UseAmount) -> AppWords {
        guard took.unpricedCalls > 0 else {
            let isFree = took.cost == 0 && took.workMs > 0
            return isFree ? "Free" : moneyWords(took.cost)
        }
        return took.cost == 0 ? moneyWords(nil) : "at least " + moneyWords(took.cost)
    }

    /// The amount of one row of a count, in what the count is in. A count this
    /// app does not know is shown as its bare number.
    public static func amount(_ amount: Int, of count: UseCount) -> AppWords {
        switch count {
        case .money: moneyWords(amount)
        case .workTime: time(ms: amount)
        default: countWords(amount)
        }
    }

    /// The days a count is of: "Jan 5", "Jan 5 to 11", "Jan 29 to Feb 4", or
    /// "Up to Jan 11" when every day before is in it. Nil for days that do not
    /// read as dates.
    public static func days(from first: Day?, to last: Day) -> AppWords? {
        guard case .words(let end) = dayWords(last) else { return nil }
        guard let first else { return "Up to " + end }
        guard case .words(let start) = dayWords(first) else { return nil }
        if first == last { return end }
        guard first.rawValue.prefix(7) == last.rawValue.prefix(7),
            let day = Int(last.rawValue.suffix(2))
        else { return start + " to " + end }
        return start + " to \(day)"
    }

    /// What a card counts, before "by": "Time".
    static let counted = WordTable<UseCount>([
        .money: "Cost", .workTime: "Time", .messages: "Messages", .jobRuns: "Job runs",
        .chats: "Chats", .toolCalls: "Tool calls", .permissionAsks: "Times I asked you",
        .tokens: "Tokens",
    ])
    /// What each of its rows is, after "by": "chat".
    static let rowsOf = WordTable<UseBy>([
        .total: "all", .tool: "tool", .model: "model", .chat: "chat", .folder: "folder",
        .job: "job", .day: "day", .weekday: "day of the week", .hour: "hour",
        .part: "kind of work", .run: "answer", .step: "step",
    ])
    /// The kinds of work a run's time is split into, by the service's names.
    static let parts: [String: AppWords] = [
        "models": "Thinking and writing", "tools": "Tools", "waiting": "Waiting for you",
    ]
    /// A card's title: "Time by chat".
    static func title(_ count: UseCount, by rows: UseBy) -> AppWords {
        guard let counted = counted.words[count], let rows = rowsOf.words[rows] else {
            return "Your usage"
        }
        return counted + " by " + rows
    }
    /// The control under the first rows of a list: "3 more".
    public static func more(_ count: Int) -> AppWords { "\(countWords(count)) more" }
    /// On a card, and where it leads.
    public static let openUsage: AppWords = "Open Usage"
}
