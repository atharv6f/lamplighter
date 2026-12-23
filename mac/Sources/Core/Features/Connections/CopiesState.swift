// What chats changed in a repository. Each coding chat works in a copy of its
// own, never in the owner's folder, and the copy stays until it is deleted.
// The owner knows a copy by the chat that made it, so that is its name here.
// Its page shows the change, carries it on in a new chat, or deletes it: the
// delete carries the commit the page showed and the copy's name as the owner
// typed it, and the service compares both.

import Foundation
import LinkRecords
import Observation
import Words

/// The chat that worked in a copy last, of those the app knows.
public func copyChat(_ copy: Copy, _ sessions: [SessionId: Session]) -> Session? {
    copy.sessions.compactMap { sessions[$0] }.max { $0.lastAt.date < $1.lastAt.date }
}

/// A copy's name for the owner: its chat's, or what made it when that chat
/// is gone.
public func copyTitle(_ copy: Copy, _ sessions: [SessionId: Session]) -> MemoryPiece {
    if let chat = copyChat(copy, sessions) { return .chat(chatName(chat)) }
    if copy.job != nil { return .words(ConnectionsWords.aJob) }
    return .words(copy.forReview ? ConnectionsWords.aReview : ConnectionsWords.aDeletedChat)
}

/// What the owner may do with a copy.
public enum CopyUse: Sendable, Equatable {
    /// The list of copies has not come.
    case loading
    /// It could not be read.
    case failed(ReadFailure)
    /// A new chat may carry on in it, only a private one when a private chat
    /// has written in it, and it may be deleted.
    case free(onlyPrivate: Bool)
    /// A review's copy, which may only be deleted.
    case review
    /// Neither, and why.
    case held(AppWords)
}

/// What the owner may do with one copy, from the list of them.
public func copyUse(_ id: WorkspaceId, _ read: ReadState<CopyListReturns>) -> CopyUse {
    switch read {
    case .notAsked, .loading: return .loading
    case .failed(let failure): return .failed(failure)
    case .loaded(let answer):
        guard let copy = answer.copies.first(where: { $0.id == id }), copy.state != .discarded
        else { return .held(ConnectionsWords.copyGone) }
        guard answer.holdersKnown else { return .held(ConnectionsWords.holdersNotKnown) }
        guard copy.heldBy == nil else { return .held(ConnectionsWords.copyInUse) }
        return copy.forReview ? .review : .free(onlyPrivate: copy.private)
    }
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
    /// The commit the change was read at, which a delete passes back.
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

/// "Continue in a new chat", with the chat's first message typed in place.
@MainActor @Observable public final class CopyContinue {
    /// The copy.
    public let copy: WorkspaceId
    /// Whether the message box is open.
    public private(set) var isOpen = false
    /// The first message, as typed.
    public var text = ""
    /// Whether the new chat is private.
    public var isPrivate = false
    /// The act that starts the chat.
    public let carryOn: ActControl<CodeCarryOnParams, CodeCarryOnReturns>?

    /// The presses for one copy, through the act runner of the source that
    /// drew the page.
    public init(copy: WorkspaceId, acts: ActRunner?) {
        self.copy = copy
        carryOn = acts?.control(for: Calls.codeCarryOn)
    }

    /// The owner pressed "Continue in a new chat". A copy a private chat
    /// has written in can be carried on only in a private chat.
    public func open(onlyPrivate: Bool) {
        isOpen = true
        text = ""
        isPrivate = onlyPrivate
    }

    /// The owner sent the first message. The new chat's session, once
    /// saved, is in the act's result.
    public func send() async {
        guard let carryOn, text.contains(where: { !$0.isWhitespace }) else { return }
        await carryOn.press(CodeCarryOnParams(workspace: copy, private: isPrivate, text: text))
    }

    /// The owner closed the message box.
    public func cancel() {
        isOpen = false
        text = ""
    }
}

/// "Delete these changes".
@MainActor @Observable public final class CopyDiscard {
    /// The copy.
    public let copy: WorkspaceId
    /// Whether the page asks for the copy's name.
    public private(set) var isAsking = false
    /// The copy's name, as the owner typed it.
    public var typed = ""
    /// The act that deletes the copy.
    public let discard: ActControl<CopyDiscardParams, CopyDiscardReturns>?

    /// The delete of one copy, through the act runner of the source that
    /// drew the page.
    public init(copy: WorkspaceId, acts: ActRunner?) {
        self.copy = copy
        discard = acts?.control(for: Calls.copyDiscard)
    }

    /// The owner pressed "Delete these changes".
    public func ask() {
        isAsking = true
        typed = ""
    }

    /// The owner pressed "Cancel".
    public func cancel() {
        isAsking = false
        typed = ""
    }

    /// Whether the typed name is the copy's, which turns the control on.
    /// The service compares it again.
    public var nameMatches: Bool { typed == copy.rawValue }

    /// The owner pressed "Delete": the commit the page showed and the name
    /// as typed go with it, so a copy that moved on is not deleted.
    public func discardIt(_ change: CopyChange) async {
        guard let discard, nameMatches else { return }
        await discard.press(
            CopyDiscardParams(workspace: copy, commit: change.commit, nameTyped: typed))
    }
}
