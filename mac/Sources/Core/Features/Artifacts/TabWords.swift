// The words of an artifact's tabs.

import LinkRecords
import Words

/// The words of an artifact's tabs.
public enum TabWords {
    /// The button that adds one, and its menu.
    public static let add: AppWords = "Add a tab"
    /// The name of one that holds a kind this app doesn't know.
    static let tab: AppWords = "Tab"
    /// What VoiceOver calls the row of them.
    public static let tabs: AppWords = "Tabs"
    /// What VoiceOver calls the button with a tab's own menu.
    public static let menu: AppWords = "Tab menu"
    /// What VoiceOver calls the field a tab is renamed in.
    public static let name: AppWords = "Tab name"
    /// Adds the same tab once more.
    public static let duplicate: AppWords = "Duplicate"
    /// Moves a tab, for whoever can't drag it.
    public static let moveLeft: AppWords = "Move left"
    /// The other way.
    public static let moveRight: AppWords = "Move right"

    /// A tab was deleted.
    public static func deleted(_ name: String) -> String { "“\(name)” deleted" }

    /// The title of the card under a number that follows a sheet.
    static func source(_ number: String, in tab: String) -> String { "\(number), in \(tab)" }
    static func follows(_ tab: String) -> String { "Changes when \(tab) does" }
    static func open(_ tab: String) -> String { "Open \(tab)" }

    /// The heading over the files that hold every tab.
    public static let saveAll: AppWords = "Save all tabs as"
    /// The heading over the files of the open tab.
    public static func only(_ tab: String) -> String { "Only “\(tab)”" }
    /// The entry that saves a folder with a file for each kind of tab:
    /// "Word, Excel and PDF files".
    static func files(_ kinds: [AppWords]) -> AppWords {
        guard let last = kinds.last else { return "" }
        guard let first = kinds.dropLast().first else { return "\(last) files" }
        let rest: AppWords = kinds.dropLast().dropFirst().reduce(first) { "\($0), \($1)" }
        return "\(rest) and \(last) files"
    }

    /// The name of a file that holds several tabs of a kind.
    static func several(_ type: ArtifactType) -> AppWords {
        switch type {
        case .document: "Documents"
        case .sheet: "Sheets"
        case .slides: "Slides"
        case .page: "Pages"
        default: "Whiteboards"
        }
    }

    /// What an artifact with tabs is, on its card.
    public static func count(_ tabs: Int) -> AppWords { "\(countWords(tabs)) tabs" }
}
