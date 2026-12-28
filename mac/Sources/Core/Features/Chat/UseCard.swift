// The card a count of the owner's own use draws in a chat: a bar for each of
// its biggest rows. Every number is the service's own count.

import LinkRecords
import Words

/// A count of the owner's own use, as its card shows it.
public struct UseCard: Sendable, Equatable {
    /// "Time by chat".
    public let title: AppWords
    /// "Jan 5 to 11", or nil when the days do not read as dates.
    public let days: AppWords?
    /// The rows, in the service's order.
    public let rows: [UseCardRow]
    /// How many more there are, which the Usage page lists.
    public let more: Int
    /// What the Usage page shows once it is opened from the card: the days
    /// counted and a list of what the rows are of, with nothing left out.
    public let usage: UsageChoice
}

/// One row of a card.
public struct UseCardRow: Sendable, Equatable {
    /// What it is of.
    public let name: UseRowName
    /// "1 h 29 min".
    public let amount: AppWords
    /// Its part of the longest row, from 0 to 1.
    public let share: Double
    /// The chat or the job it opens.
    public let opens: Route?
}

/// What a row is called.
public enum UseRowName: Sendable, Equatable {
    /// A tool of Lamplighter's own, a day or a kind of work, in the app's
    /// words.
    case words(AppWords)
    /// Another tool, by its name read as words.
    case tool(RecordText)
    /// Anything else, as the service gave it.
    case text(MarkedText)
}

/// The card of a count.
public func useCard(_ item: UseItem) -> UseCard {
    let top = max(item.rows.map(\.amount).max() ?? 0, 1)
    return UseCard(
        title: UseWords.title(item.count, by: item.by),
        days: UseWords.days(from: item.first, to: item.last),
        rows: item.rows.map { row in
            UseCardRow(
                name: rowName(row.label, by: item.by),
                amount: UseWords.amount(row.amount, of: item.count),
                share: Double(max(row.amount, 0)) / Double(top),
                opens: row.opens.flatMap(placeOf))
        },
        more: item.more, usage: usageChoice(item))
}

private func usageChoice(_ item: UseItem) -> UsageChoice {
    guard let last = dayStart(item.last) else { return UsageChoice() }
    // A count of every day doesn't say which was the first, so the page then
    // shows the year up to the last. A model picked the days, and a first day
    // ages ago would have the page draw a bar for each month since.
    let ofYear = last.moved(-1, .year).moved(1, .day)
    let first = item.first.flatMap(dayStart).map { max($0, last.moved(-10, .year)) } ?? ofYear
    let list: UsageList =
        switch item.by {
        case .model: .models
        case .folder: .folders
        default: .things
        }
    return UsageChoice(on: UsageDays(first, last), list: list)
}

private func rowName(_ label: MarkedText, by rows: UseBy) -> UseRowName {
    switch rows {
    case .tool:
        switch ToolNames.name(label.text) {
        case .words(let words): return .words(words)
        case .named(let name): return .tool(name)
        }
    case .day:
        guard case .words(let day) = dayWords(Day(rawValue: label.text)) else {
            return .text(label)
        }
        return .words(day)
    case .part: return UseWords.parts[label.text].map(UseRowName.words) ?? .text(label)
    default: return .text(label)
    }
}

/// The page of a chat's or a job's link. Nil for any other text, so a link
/// this app does not know opens nothing.
private func placeOf(_ link: String) -> Route? {
    let parts = link.split(separator: "/", omittingEmptySubsequences: false)
    guard parts.count == 4, parts[0] == "lamplighter:", parts[1].isEmpty, !parts[3].isEmpty
    else { return nil }
    switch parts[2] {
    case "chat": return .chat(SessionId(rawValue: String(parts[3])))
    case "job": return .job(JobId(rawValue: String(parts[3])))
    default: return nil
    }
}
