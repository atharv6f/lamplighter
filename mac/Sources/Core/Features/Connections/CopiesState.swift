// The working copies page and the page of one copy's change. A copy is
// carried on in a new coding chat, whose first message the owner types in
// place, or discarded from its change's page: the discard carries the
// commit the page showed and the copy's name as the owner typed it, and the
// service compares both.

import Foundation
import LinkRecords
import Observation
import Words

/// What the working copies page shows.
public struct CopiesState: Sendable, Equatable {
    /// The copies, or why they are not shown.
    public let list: CopiesList
    /// Whether the service knows which chat holds each copy. Until it does,
    /// no copy can be discarded, and the page says so.
    public let holdersKnown: Bool
}

/// The copies, as the page shows them.
public enum CopiesList: Sendable, Equatable {
    /// The list has not come.
    case loading
    /// It could not be read.
    case failed(ReadFailure)
    /// The copies, newest first.
    case rows([CopyRow])
}

/// One copy's row.
public struct CopyRow: Sendable, Equatable, Identifiable {
    /// The copy.
    public let id: WorkspaceId
    /// The repository it copies.
    public let repo: RecordText
    /// Who holds it, when it was made, and how it is marked.
    public let line: [MemoryPiece]
    /// Whether a new chat may carry on in it: not a review's copy, and not
    /// while a chat's run works in it.
    public let carriesOn: Bool
    /// Whether only a private chat may carry on in it.
    public let onlyPrivate: Bool
    /// Whether a chat's run works in it, which shows "See the change" in
    /// place of "Carry on" and "Discard".
    public let held: Bool
}

/// Builds the working copies page.
public func copiesState(
    _ read: ReadState<CopyListReturns>, sessions: [SessionId: Session], now: Date,
    zone: DrawingZone
) -> CopiesState {
    switch read {
    case .notAsked, .loading: return CopiesState(list: .loading, holdersKnown: true)
    case .failed(let failure): return CopiesState(list: .failed(failure), holdersKnown: true)
    case .loaded(let answer):
        let rows = answer.copies.filter { $0.state != .discarded }.map {
            copyRow($0, holdersKnown: answer.holdersKnown, sessions, now: now, zone: zone)
        }
        return CopiesState(list: .rows(rows), holdersKnown: answer.holdersKnown)
    }
}

private func copyRow(
    _ copy: Copy, holdersKnown: Bool, _ sessions: [SessionId: Session], now: Date,
    zone: DrawingZone
) -> CopyRow {
    var line = holderLine(copy, holdersKnown: holdersKnown, sessions)
    if let made = copy.createdAt?.date {
        line.append(.words(" " + madeWords(made, now: now, zone: zone)))
    }
    if copy.readOutside { line.append(.words(" Has read outside text.")) }
    if copy.private { line.append(.words(" Only a private chat may carry on in it.")) }
    return CopyRow(
        id: copy.id, repo: RecordText(copy.repo), line: line,
        carriesOn: !copy.forReview && copy.heldBy == nil && holdersKnown,
        onlyPrivate: copy.private, held: copy.heldBy != nil)
}

/// Who holds the copy, as the first words of its line.
private func holderLine(_ copy: Copy, holdersKnown: Bool, _ sessions: [SessionId: Session])
    -> [MemoryPiece]
{
    if copy.forReview { return [.words("A review's copy. Read only.")] }
    guard holdersKnown else { return [.words("Whether a chat holds it is not known yet.")] }
    guard let holder = copy.heldBy else { return [.words("No chat is working in it.")] }
    guard let session = sessions[holder] else { return [.words("In use by a chat.")] }
    return [.words("In use by the chat "), .chat(chatName(session)), .words(".")]
}

private func madeWords(_ made: Date, now: Date, zone: DrawingZone) -> AppWords {
    let near = MemoryDays.near(made, now: now, in: zone)
    let time = clockTime(made, in: zone)
    if near == "today" || near == "yesterday" { return "Made \(near) at \(time)." }
    return "Made \(MemoryDays.onNear(made, now: now, in: zone))."
}

/// A copy's change, as its page shows it.
public enum CopyChangesState: Sendable, Equatable {
    /// The change has not come.
    case loading
    /// It could not be read.
    case failed(ReadFailure)
    /// The change.
    case change(CopyChange)
}

/// One copy's change.
public struct CopyChange: Sendable, Equatable {
    /// The copy.
    public let copy: Copy
    /// The commit the change was read at, which a discard passes back.
    public let commit: String?
    /// Each changed path.
    public let files: [ChangedFileRow]
    /// The change as a diff, cut when long.
    public let text: MarkedText
    /// Why the change could not be read, when it could not.
    public let problem: MarkedText?
}

/// One changed path's row.
public struct ChangedFileRow: Sendable, Equatable, Identifiable {
    /// The path, which names the row.
    public let id: String
    /// The path, as the page draws it.
    public let path: RecordText
    /// Lines added and removed, as "+12  -3", or what it is when it is not
    /// text.
    public let counts: AppWords
    /// What the path can do beyond its text, such as "can run code".
    public let marks: [AppWords]
}

/// Builds a copy's change.
public func copyChangesState(_ read: ReadState<CopyChangesReturns>) -> CopyChangesState {
    switch read {
    case .notAsked, .loading: return .loading
    case .failed(let failure): return .failed(failure)
    case .loaded(let answer):
        return .change(
            CopyChange(
                copy: answer.copy, commit: answer.commit, files: answer.files.map(fileRow),
                text: answer.text, problem: answer.problem))
    }
}

private func fileRow(_ file: ChangedFile) -> ChangedFileRow {
    var marks: [AppWords] = []
    if file.canRunCode { marks.append("can run code") }
    if file.changesHowShown { marks.append("changes how GitHub shows it") }
    let counts: AppWords
    switch (file.added, file.removed) {
    case (nil, _), (_, nil): counts = file.status == "deleted" ? "removed" : "not text"
    case (let added?, 0): counts = "+\(added)"
    case (0, let removed?): counts = "-\(removed)"
    case (let added?, let removed?): counts = "+\(added)  -\(removed)"
    }
    return ChangedFileRow(
        id: file.path, path: RecordText(file.path, look: .mono), counts: counts, marks: marks)
}

/// The working copies page's presses: carrying on in a copy, with the first
/// message typed in place.
@MainActor @Observable public final class CopiesActs {
    /// The copy whose field is open, if one is.
    public private(set) var carrying: WorkspaceId?
    /// The first message, as typed.
    public var text = ""
    /// Whether the new chat is private.
    public var isPrivate = false
    /// "Carry on".
    public let carryOn: ActControl<CodeCarryOnParams, CodeCarryOnReturns>?

    /// The presses, through the act runner of the source that drew the
    /// page.
    public init(acts: ActRunner?) {
        carryOn = acts?.control(for: Calls.codeCarryOn)
    }

    /// The owner pressed "Carry on" on a copy's row: its field opens. A
    /// private copy can be carried on only in a private chat.
    public func open(_ row: CopyRow) {
        carrying = row.id
        text = ""
        isPrivate = row.onlyPrivate
    }

    /// The owner sent the first message. The new chat's session, once
    /// saved, is in the act's result.
    public func send() async {
        guard let carryOn, let carrying, text.contains(where: { !$0.isWhitespace }) else {
            return
        }
        await carryOn.press(CodeCarryOnParams(workspace: carrying, private: isPrivate, text: text))
    }

    /// The owner closed the field.
    public func cancel() {
        carrying = nil
        text = ""
    }
}

/// A copy's change's presses: discarding it.
@MainActor @Observable public final class CopyDiscard {
    /// The copy.
    public let copy: WorkspaceId
    /// The copy's name, as the owner typed it.
    public var typed = ""
    /// "Discard this copy".
    public let discard: ActControl<CopyDiscardParams, CopyDiscardReturns>?

    /// The discard of one copy, through the act runner of the source that
    /// drew the page.
    public init(copy: WorkspaceId, acts: ActRunner?) {
        self.copy = copy
        discard = acts?.control(for: Calls.copyDiscard)
    }

    /// Whether the typed name is the copy's, which turns the control on.
    /// The service compares it again.
    public var nameMatches: Bool { typed == copy.rawValue }

    /// The owner pressed "Discard this copy": the commit the page showed
    /// and the name as typed go with it, so a copy that moved on is not
    /// discarded.
    public func discardIt(_ change: CopyChange) async {
        guard let discard, nameMatches else { return }
        await discard.press(
            CopyDiscardParams(workspace: copy, commit: change.commit, nameTyped: typed))
    }
}
