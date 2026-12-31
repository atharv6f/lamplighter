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
