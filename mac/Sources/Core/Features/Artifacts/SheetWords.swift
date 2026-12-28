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
