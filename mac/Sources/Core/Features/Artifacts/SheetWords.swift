// The app's own words on a sheet's page.

import LinkRecords
import Words

/// The app's own words on a sheet's page.
public enum SheetWords {
    /// In a sheet's place, when it takes more than a moment.
    public static let workingOut: AppWords = "Working out the sums…"

    /// Before the service's reason, when a table's formulas couldn't be worked out.
    static let sumsNotShown: AppWords = "What you typed is saved, but the sums can't be shown now."

    /// In the empty row at the end of a table, which adds one when typed in.
    static let addARow: AppWords = "Add a row"
    /// On the sign at a row's end.
    static let deleteThisRow: AppWords = "Delete this row"

    /// On the sign at a row's end that colors it, and on the card it opens.
    static let colorThisRow: AppWords = "Color this row"
    /// On that sign when the row has a color.
    static func rowIs(_ color: SheetColor) -> AppWords {
        "Color this row, now \(name(of: color))"
    }
    /// What is read out of a row with a color.
    static func colored(_ color: SheetColor) -> AppWords { "Colored \(name(of: color))" }
    /// A color's name.
    static func name(of color: SheetColor) -> AppWords {
        switch color {
        case .yellow: "yellow"
        case .orange: "orange"
        case .red: "red"
        case .green: "green"
        case .blue: "blue"
        }
    }
    /// The colors chosen are for the row alone.
    static let onlyThisRow: AppWords = "Only this row"
    /// They are for every row that has this in common.
    static func everyRow(where words: String) -> String { "Every row where \(words)" }
    /// What a day of today has in common with others.
    static let isToday: AppWords = "is today"
    /// What a ticked row has in common with others.
    static let isTicked: AppWords = "is ticked"
    /// What a row that isn't ticked has in common with others.
    static let isNotTicked: AppWords = "isn't ticked"
    /// What a cell has in common with those that say the same.
    static func isSaid(_ text: String) -> String { "is \(text)" }
    /// In the name of a mark, after its column's name.
    static let today: AppWords = "today"
    /// In the name of a mark, after the name of a column of ticks.
    static let yes: AppWords = "yes"
    /// In the name of a mark, after the name of a column of ticks.
    static let no: AppWords = "no"
    /// Takes a row's color away.
    static let noColor: AppWords = "No color for this row"
    /// Gives a row that said its own color back to the marks above the table.
    static let asTheMarks: AppWords = "Let the colors above the table decide"
    /// Takes a color with its meaning out of the table.
    static let takeColorOff: AppWords = "Take this color off"

    /// How many rows the filters show.
    static func rowsShown(_ rows: Int, of all: Int) -> AppWords {
        "\(countWords(rows)) of \(countWords(all)) rows"
    }
    /// Behind the total of the rows that show: "of $227.50".
    static func ofAll(_ whole: String) -> String { "of \(whole)" }
    /// Takes every filter off a table, or the one of a column.
    static let showAll: AppWords = "Show all"
    /// On a filter over the table.
    static let takeFilterOff: AppWords = "Take this filter off"
    /// The rows go back to the order they were added in.
    static let noOrder: AppWords = "Don't sort"
    /// Before the first and the last value that show.
    static let from: AppWords = "From"
    static let to: AppWords = "To"
    /// In the field that finds one of many choices.
    static let find: AppWords = "Find"
    /// The cells with nothing in them.
    static let empty: AppWords = "Empty"
    /// The choices that are left out of a long list.
    static func moreChoices(_ count: Int) -> AppWords { "\(countWords(count)) more" }

    /// The two orders a column's rows can be in, first the rising one.
    static func orders(of type: String) -> (up: AppWords, down: AppWords) {
        switch type {
        case "number", "money", "percent": ("Smallest first", "Largest first")
        case "date": ("Oldest first", "Newest first")
        case "tick": ("Not ticked first", "Ticked first")
        default: ("A to Z", "Z to A")
        }
    }

    /// The days that move on with time, as the service names them.
    static let periods: [(name: String, words: AppWords)] = [
        ("today", "Today"), ("this week", "This week"), ("before this week", "Before this week"),
        ("this month", "This month"), ("this year", "This year"),
    ]

    /// What a cell of a tick or an empty one is called in a filter.
    static func choice(_ words: String, of type: String) -> String {
        if type == "tick" { return words == "Yes" ? "Ticked" : "Not ticked" }
        return words.isEmpty ? empty.text : words
    }

    /// A filter in a few words: "What for: Meals".
    static func filter(_ filter: ShownTable.Filter, by column: ShownTable.Column) -> String {
        "\(column.name): \(shows(filter, column.type))"
    }

    private static func shows(_ filter: ShownTable.Filter, _ type: String) -> String {
        if let words = filter.words {
            let names = words.map { choice($0, of: type) }
            return names.count > 2
                ? "\(countWords(names.count)) picked"
                : names.joined(separator: ", ")
        }
        if let during = filter.during {
            return periods.first { $0.name == during }?.words.text.lowercased() ?? during
        }
        let isDay = type == "date"
        switch (filter.from?.text, filter.to?.text) {
        case (let from?, let to?): return "\(from) to \(to)"
        case (let from?, nil): return isDay ? "\(from) or later" : "\(from) or more"
        case (nil, let to?): return isDay ? "\(to) or earlier" : "\(to) or less"
        case (nil, nil): return ""
        }
    }

    /// A long sheet shows its first rows only.
    static func shownOf(rows: Int, of all: Int) -> AppWords {
        "The first \(countWords(rows)) of \(countWords(all)) rows"
    }

    /// The rows a number counts that its card doesn't show.
    static func moreRows(_ count: Int) -> AppWords {
        count == 1 ? "1 more row" : "\(countWords(count)) more rows"
    }

    /// What the rows came from: "From 3 emails".
    static func from(_ came: RowsCameFrom) -> AppWords {
        let one = came.count == 1
        let things: AppWords =
            switch came.kind {
            case .email: one ? "email" : "emails"
            case .file: one ? "file" : "files"
            case .web: one ? "web page" : "web pages"
            case .event: one ? "event" : "events"
            case .chat: one ? "chat" : "chats"
            default: one ? "source" : "sources"
            }
        return "From \(countWords(came.count)) " + things
    }

    /// Why a typed cell isn't saved. The service's own words say what was
    /// wrong with it.
    static func notSaved(_ state: ActState) -> String {
        switch state {
        case .refused(let refused):
            refused.refusal?.message.text ?? ActWords.didNotWork.text + "."
        case .ended(.notSent): ActWords.notRunning.text
        default: ActWords.notConfirmed.text + "."
        }
    }

    /// What is behind a number couldn't be worked out.
    public static let couldNotWorkOut: AppWords = "Couldn't work this out just now."
}
