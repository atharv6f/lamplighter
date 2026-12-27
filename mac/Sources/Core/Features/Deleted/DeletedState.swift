// The page of deleted things as one value: a row for each thing that can come
// back, the newest first, and whether all of it can be emptied. A thing
// brought back stays where it was in the list while the page is open, with
// words that say so, though the service lists it no more.

import Foundation
import LinkRecords
import Words

/// The page of deleted things.
public struct DeletedState: Sendable, Equatable {
    /// The rows.
    public let rows: DeletedRows
    /// Whether "Empty" is drawn, and may be pressed: there is something to
    /// empty and the source takes the act.
    public let empty: MaySend
}

/// The rows, as the read has them.
public enum DeletedRows: Sendable, Equatable {
    /// The list is on its way.
    case loading
    /// The list could not be read.
    case couldNotRead
    /// One row for each thing. Empty when nothing is deleted.
    case listed([DeletedRow])
}

/// One deleted thing.
public struct DeletedRow: Sendable, Equatable, Identifiable {
    /// Which deletion it is.
    public let id: DeletedKey
    /// The thing, as "Bring back" sends it.
    public let thing: DeletedThing
    /// What it was called. Nil for a chat that had no name and no words.
    public let name: RecordText?
    /// "Chat, deleted today".
    public let line: AppWords
    /// Whether it is back where it was.
    public let isBack: Bool
    /// Whether "Bring back" may be pressed.
    public let bringBack: MaySend
    /// Where the act of "Bring back" is.
    public let act: ActState
}

/// What the page is built from beyond its presses.
public struct DeletedInputs: Sendable {
    /// The source's state.
    public let state: WatcherState
    /// The list, as the page's read holds it.
    public let list: ReadState<DeletedListReturns>
    /// What the last hello of the source said it offers.
    public let facts: LinkFacts?
    /// The time now.
    public let now: Date
    /// The zone days are said in.
    public let zone: DrawingZone

    /// Gathers the inputs.
    public init(
        state: WatcherState, list: ReadState<DeletedListReturns>, facts: LinkFacts?, now: Date,
        zone: DrawingZone
    ) {
        self.state = state
        self.list = list
        self.facts = facts
        self.now = now
        self.zone = zone
    }
}

/// The page from its inputs and its presses.
@MainActor public func deletedState(
    _ inputs: DeletedInputs, presses: DeletedPresses
) -> DeletedState {
    switch inputs.list {
    case .notAsked, .loading: return DeletedState(rows: .loading, empty: .leftOut)
    case .failed: return DeletedState(rows: .couldNotRead, empty: .leftOut)
    case .loaded(let answer):
        let empty = inputs.state.maySend(Calls.deletedEmpty.row, offered: inputs.facts)
        return DeletedState(
            rows: .listed(rows(answer.things, inputs, presses)),
            empty: answer.things.isEmpty ? .leftOut : empty)
    }
}

@MainActor private func rows(
    _ listed: [DeletedThing], _ inputs: DeletedInputs, _ presses: DeletedPresses
) -> [DeletedRow] {
    let still = Set(listed.map(DeletedKey.init))
    let all = listed + presses.broughtBack.filter { !still.contains(DeletedKey($0)) }
    let may = inputs.state.maySend(Calls.deletedBringBack.row, offered: inputs.facts)
    return all.sorted(by: isListedBefore).map { row($0, may, inputs, presses) }
}

/// The newest first. Two things deleted in one moment go by their ids, so a
/// row never moves while the page is open.
private func isListedBefore(_ one: DeletedThing, _ other: DeletedThing) -> Bool {
    let (first, second) = (one.deletedAt.date, other.deletedAt.date)
    return first == second ? one.id < other.id : first > second
}

@MainActor private func row(
    _ thing: DeletedThing, _ may: MaySend, _ inputs: DeletedInputs, _ presses: DeletedPresses
) -> DeletedRow {
    let key = DeletedKey(thing)
    let act = presses.control(of: key)?.state ?? .ready
    return DeletedRow(
        id: key, thing: thing, name: name(of: thing),
        line: DeletedWords.line(thing, now: inputs.now, in: inputs.zone), isBack: act == .done,
        bringBack: may, act: act)
}

/// A skill is called what its page calls it, not by its name in a folder.
private func name(of thing: DeletedThing) -> RecordText? {
    if thing.thingKind == .skill { return skillName(SkillName(rawValue: thing.id)) }
    return thing.title.isEmpty ? nil : RecordText(thing.title)
}
