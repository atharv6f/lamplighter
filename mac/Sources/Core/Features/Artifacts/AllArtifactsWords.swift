// The words of the page of everything Lamplighter made.

import Foundation
import LinkRecords
import Words

/// The words of the page of all artifacts.
public enum AllArtifactsWords {
    /// The page's title.
    public static let title: AppWords = "Artifacts"
    /// The search field, as VoiceOver says it.
    public static let searchField: AppWords = "Search artifacts"
    /// In the search field while nothing is typed.
    public static let search: AppWords = "Search"
    /// The row of types, as VoiceOver says it.
    public static let types: AppWords = "Type"
    /// In the empty message box.
    public static let askOrMake: AppWords = "Ask, or make something"
    /// Nothing was made yet.
    static let none: AppWords = "Nothing here yet"
    /// Nothing is of the type picked, or has the words typed.
    static let nothingFound: AppWords = "Nothing found"
    /// Puts a job's earlier artifacts away again.
    static let hideEarlier: AppWords = "Hide earlier"
    /// Shows a job's earlier artifacts.
    static func earlier(_ count: Int) -> AppWords { countWords(count) + " earlier" }

    /// The types to pick from, every type first.
    public static let choices: [(value: ArtifactType?, words: AppWords)] = [
        (nil, "All"), (.document, "Documents"), (.slides, "Slides"), (.sheet, "Sheets"),
        (.page, "Pages"), (.whiteboard, "Whiteboards"),
    ]

    /// Where an artifact comes from, on its card.
    static func from(_ listed: ListedArtifact, now: Date, in zone: DrawingZone) -> AppWords {
        if listed.job?.keeps == true { return "Kept by a job" }
        let day = ChatsInOrderWords.day(of: listed.changedAt.date, now: now, in: zone)
        if listed.job != nil { return day + ", from a job" }
        // With its chat deleted, only the day is left to say.
        return listed.session == nil ? day : day + ", from a chat"
    }
}
