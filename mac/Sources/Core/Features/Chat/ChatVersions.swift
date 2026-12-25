// The versions of a chat. The owner can change a message and send it again:
// the new one stands in its place, and what came after the old one becomes
// an earlier version of the chat. The timeline keeps every item, so the page
// works out from it which of them to draw: the newest version, or an
// earlier one the owner looks back at.

import LinkRecords

/// The versions of one message, as the arrows under it draw them.
public struct MessageVersions: Sendable, Equatable {
    /// Which version this is, from 1, the first one sent.
    public let number: Int
    /// How many there are.
    public let count: Int
    /// The one before it, which the arrow back shows.
    public let earlier: ItemId?
    /// The one after it, which the arrow on shows.
    public let later: ItemId?
}

/// The items of one version of a chat.
struct ShownVersion: Equatable {
    /// Its items, oldest first.
    let items: [Item]
    /// Whether the chat went on from another version since.
    let isEarlier: Bool
    /// Whether a message in it stands in place of one older than every item
    /// held, so what comes before it is not known until that one is read.
    let missesReplaced: Bool
}

/// The changed messages among a chat's items.
struct ChatVersions {
    private let items: [Item]
    /// Where each item is.
    private var places: [String: Int] = [:]
    /// The places of the messages sent in place of another, oldest first.
    private var changes: [Int] = []
    /// The message sent in place of each that was changed.
    private var after: [ItemId: ItemId] = [:]

    /// Reads the items, oldest first.
    init(_ items: [Item]) {
        self.items = items
        for (place, item) in items.enumerated() {
            if let id = item.idText { places[id] = place }
            guard case .message(let message) = item, let old = message.standsInFor else {
                continue
            }
            changes.append(place)
            after[old] = message.id
        }
    }

    /// The newest version. `onTheirWay` are the messages that changed ones
    /// not yet among the items will stand in for: the chat goes on from
    /// before each, from the press on.
    func newest(onTheirWay: [ItemId] = []) -> ShownVersion {
        let ends = onTheirWay.map { message in place(of: message).flatMap(start(at:)) ?? 0 }
        return version(upTo: ends.min() ?? items.count, isEarlier: false)
    }

    /// The newest version that holds the item: the chat as it was just
    /// before a changed message took the item out of it, or as it is now
    /// when none did.
    func version(holding item: ItemId) -> ShownVersion {
        guard let end = end(holding: item) else { return newest() }
        return version(upTo: end, isEarlier: true)
    }

    /// Whether the item is among those read.
    func hold(_ item: ItemId) -> Bool { place(of: item) != nil }

    /// Whether a changed message took the item out of the newest version.
    func isEarlier(_ item: ItemId) -> Bool {
        end(holding: item) != nil
    }

    /// The versions of a message, or nil when it has one. Nil too while its
    /// first is not among the items, since its number is not known then.
    func versions(of message: ItemId) -> MessageVersions? {
        var number = 1
        var first = message
        while let old = replaced(by: first) {
            guard places[old.rawValue] != nil else { return nil }
            first = old
            number += 1
        }
        var count = number
        var last = message
        while let new = after[last] {
            last = new
            count += 1
        }
        guard count > 1 else { return nil }
        return MessageVersions(
            number: number, count: count, earlier: replaced(by: message), later: after[message])
    }

    /// The items up to a place, without the versions before the ones they
    /// go on from. It walks back: at a changed message, it goes on from
    /// before the first version of that message.
    private func version(upTo end: Int, isEarlier: Bool) -> ShownVersion {
        var kept: [Item] = []
        var missesReplaced = false
        var place = end - 1
        while place >= 0 {
            kept.append(items[place])
            let start = start(at: place)
            missesReplaced = start == nil
            place = (start ?? 0) - 1
        }
        return ShownVersion(
            items: kept.reversed(), isEarlier: isEarlier, missesReplaced: missesReplaced)
    }

    /// Where the first version is of the message at a place, or the place
    /// itself for any other item. Nil when that version is not held: it is
    /// older than every item that is.
    private func start(at place: Int) -> Int? {
        var start = place
        while case .message(let message) = items[start], let old = message.standsInFor {
            guard let earlier = self.place(of: old) else { return nil }
            start = earlier
        }
        return start
    }

    /// Where the changed message is that took the item out of the chat.
    private func end(holding item: ItemId) -> Int? {
        guard let place = place(of: item) else { return nil }
        return changes.first { change in
            guard change > place, case .message(let message) = items[change],
                let old = message.standsInFor
            else { return false }
            // One not held is older than every item, this one too.
            return (self.place(of: old) ?? 0) <= place
        }
    }

    private func replaced(by message: ItemId) -> ItemId? {
        guard let place = place(of: message), case .message(let item) = items[place] else {
            return nil
        }
        return item.standsInFor
    }

    private func place(of item: ItemId) -> Int? { places[item.rawValue] }
}

extension MessageItem {
    /// The message this one stands in for. One the owner took back stands in
    /// for none.
    var standsInFor: ItemId? { takenBack ? nil : replaces }
}

/// The messages of a version that the owner can change, as the service
/// takes them: their own words, that started a run, with only runs that a
/// message started from there on. A run whose record is not held may be a
/// job's, whose result is never taken out of a chat.
func changeableMessages(_ items: [Item], runs: [RunId: Run]) -> Set<ItemId> {
    var started: [RunId: ItemId] = [:]
    var sinceJob = 0
    for (place, item) in items.enumerated() {
        guard let run = item.run else { continue }
        if runs[run]?.trigger != .message { sinceJob = place + 1 }
        if case .message(let message) = item, started[run] == nil { started[run] = message.id }
    }
    let changeable = items[sinceJob...].compactMap { item -> ItemId? in
        guard case .message(let message) = item, let run = message.run, !message.takenBack,
            message.text.source == .you, started[run] == message.id
        else { return nil }
        return message.id
    }
    return Set(changeable)
}
