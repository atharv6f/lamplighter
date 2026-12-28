// Filter on the usage page: the folders and the models, each to count or not,
// and the chats and jobs once a name is typed.

import Foundation
import LinkRecords
import Words

/// The filter's list as one value.
public struct UsageFilter: Sendable, Equatable {
    /// The chats and jobs that fit what is typed. Empty while nothing is.
    public let things: [UsageFilterRow]
    /// The folders that fit.
    public let folders: [UsageFilterRow]
    /// The models that fit.
    public let models: [UsageFilterRow]

    /// Whether nothing fits what is typed.
    public var isEmpty: Bool { things.isEmpty && folders.isEmpty && models.isEmpty }
}

/// One thing to count or not.
public struct UsageFilterRow: Sendable, Equatable {
    /// Which.
    public let thing: UsageKept
    /// What it cost in the days shown, or how long it took where the page
    /// shows no money.
    public let amount: AppWords
    /// Whether it is counted by name.
    public let isOn: Bool
}

/// The most chats and jobs listed for a name typed, so the list stays on the
/// page. A longer name finds the rest.
private let mostThings = 8

/// The filter's list, from the usage of the days shown with nothing left out.
public func usageFilter(
    _ used: UsageViewReturns, choice: UsageChoice, typed: String, showsMoney: Bool
) -> UsageFilter {
    let word = typed.trimmingCharacters(in: .whitespaces)
    func rows(_ found: [UseRow]) -> [UsageFilterRow] {
        found.compactMap { row in
            let thing = usageKept(row)
            guard isPickable(row.key.kind), fits(thing.name, word) else { return nil }
            return UsageFilterRow(
                thing: thing,
                amount: showsMoney
                    ? UseWords.cost(row.took) : UseWords.time(ms: row.took.workMs),
                isOn: choice.keeps(row.key))
        }
    }
    return UsageFilter(
        things: word.isEmpty ? [] : Array(rows(used.things).prefix(mostThings)),
        folders: rows(used.folders), models: rows(used.models))
}

/// Whether a kind of row can be told apart by the owner: what was deleted has
/// no name left to pick it by.
private func isPickable(_ kind: UseKind) -> Bool {
    [.chat, .job, .folder, .noFolder, .jobs, .model].contains(kind)
}

private func fits(_ name: UsageThingName, _ word: String) -> Bool {
    let text =
        switch name {
        case .words(let words): words.text
        case .text(let marked): marked.text
        }
    return word.isEmpty
        || text.range(of: word, options: [.caseInsensitive, .diacriticInsensitive]) != nil
}
