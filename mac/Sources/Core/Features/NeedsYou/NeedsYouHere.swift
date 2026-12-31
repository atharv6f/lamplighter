// What waits in one place, for the card on its page: the first thing it needs
// the owner for, and when there is none, the first one they put off, which
// they may bring back.

import Foundation
import LinkRecords
import Words

/// What a page says of the thing that needs the owner there.
public enum NeedsYouHere: Sendable, Equatable {
    /// It needs them now.
    case waits(AttentionEntry)
    /// They put it off until its time.
    case putOff(AttentionEntry)
}

/// What the page of the place says. Nil when nothing there needs the owner.
@MainActor public func needsYouHere(
    _ place: NeedsYouPlace, store: Store, now: Date
) -> NeedsYouHere? {
    let here = store.attention.filter { needsYouPlace(of: $0, in: store) == place }
    if let first = needsYouNow(here, now: now).first { return .waits(first) }
    let putOff = here.filter { isPutOff($0, now: now) }
    return putOff.min { ($0.since.date, $0.id) < ($1.since.date, $1.id) }.map { .putOff($0) }
}

/// Whether all that the place needs was put off.
@MainActor public func needsYouPutOff(
    _ place: NeedsYouPlace, store: Store, now: Date
) -> Bool {
    if case .putOff? = needsYouHere(place, store: store, now: now) { return true }
    return false
}

/// The card for a thing with no card of its own, which only a question for a
/// yes, one with ready answers and an app to connect have.
public struct NeedsYouCard: Sendable, Equatable {
    /// What it needs.
    public let title: NeedsYouText
    /// Why.
    public let why: NeedsYouText?
    /// The run that "Done" marks as seen, which takes the card away.
    public let done: RunId?
    /// The run that "Run it again" starts again. Only a chat's: a job's page
    /// has that press already.
    public let again: RunId?
}

/// The card of the entry, or nil when a card of its own asks it.
@MainActor public func needsYouCard(_ entry: AttentionEntry, store: Store) -> NeedsYouCard? {
    switch entry.kind {
    case .question, .choice, .jobOver: return nil
    case .connect where entry.app != nil: return nil
    default: break
    }
    let ofARun = [.failedRun, .unfinishedRun, .yoursToDo].contains(entry.kind)
    return NeedsYouCard(
        title: needsYouText(entry, in: store), why: needsYouWhy(entry),
        done: ofARun ? entry.run : nil,
        again: entry.kind == .failedRun && entry.job == nil ? entry.run : nil)
}
