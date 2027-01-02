// The words of every deletion: the entry and the button that ask for one,
// the question, and what happens with it.

import Words

/// The words of deleting something.
public enum DeletingWords {
    /// The entry of a row's menu, the button on a page, and the yes to the
    /// question.
    public static let delete: AppWords = "Delete"
    /// The way out of the question, which deletes nothing.
    public static let cancel: AppWords = "Cancel"
    /// The one button once the question only says what stayed.
    public static let close: AppWords = "Close"
    /// The tooltip of a row's three dots.
    public static let more: AppWords = "More"
    /// In the question, for what is kept a while.
    static let comesBack: AppWords = "You can bring it back for 30 days."
    /// The same for several things.
    static let theyComeBack: AppWords = "You can bring them back for 30 days."
    /// The same for every chat, and what doesn't go with them.
    static let restStays: AppWords =
        "Your jobs, artifacts and memory stay. You can bring chats back for 30 days."
    /// In the question about several chats, for those that can't go now: one
    /// at work, one that waits for the owner, or one with nothing saved yet.
    static func unfinished(_ staying: Int) -> AppWords {
        switch staying {
        case 0: ""
        case 1: "1 chat that isn't finished stays. "
        default: "\(staying) chats that aren't finished stay. "
        }
    }
    /// After a yes that could not be sent, as while the service restarts. No
    /// other line would say that nothing happened.
    public static let notSent: AppWords =
        "Nothing was deleted, because Lamplighter isn't connected right now."
}

extension Deletable {
    /// The question's title. The name stands under it.
    public var question: AppWords {
        switch self {
        case .chat: "Delete this chat?"
        case .chats(1, .inFolder, staying: 0): "Delete the chat in this folder?"
        case .chats(let count, .inFolder, staying: 0): "Delete the \(count) chats in this folder?"
        case .chats(1, _, staying: _): "Delete 1 chat?"
        case .chats(let count, .all, staying: 0): "Delete all \(count) chats?"
        case .chats(let count, _, staying: _): "Delete \(count) chats?"
        case .job: "Delete this job?"
        case .check: "Delete this check?"
        case .jobDraft(_, isChange: false): "Delete this unsaved job?"
        case .jobDraft(_, isChange: true): "Delete this unsaved change?"
        case .folder: "Delete this folder?"
        case .skill: "Delete this skill?"
        case .fact: "Delete this fact?"
        case .comment: "Delete this comment?"
        case .artifact: "Delete this artifact?"
        case .everythingDeleted: "Delete everything here for good?"
        }
    }

    /// The words of the button that deletes.
    public var yes: AppWords {
        switch self {
        case .everythingDeleted: DeletedWords.empty
        case .chats(let count, _, staying: _) where count > 1: "Delete \(count) chats"
        default: DeletingWords.delete
        }
    }

    /// What happens with it, and whether it can come back.
    public var consequence: AppWords {
        switch self {
        case .chat, .artifact: DeletingWords.comesBack
        case .chats(let count, let group, let staying):
            DeletingWords.unfinished(staying)
                + (group == .all
                    ? DeletingWords.restStays
                    : count == 1 ? DeletingWords.comesBack : DeletingWords.theyComeBack)
        case .job:
            "It stops now. Its past chats and anything it sent stay. " + DeletingWords.comesBack
        case .check:
            "It stops looking, and the chat it is in stays. " + DeletingWords.comesBack
        case .jobDraft(_, isChange: false): "This can't be undone."
        case .jobDraft(_, isChange: true): "The job stays as it is."
        case .folder(_, chats: 0): DeletingWords.comesBack
        case .folder(_, chats: 1):
            "Its chat is kept and goes back to the list. " + DeletingWords.comesBack
        case .folder(_, let chats):
            "Its \(chats) chats are kept and go back to the list. " + DeletingWords.comesBack
        case .skill: "Lamplighter won't use it any more. " + DeletingWords.comesBack
        case .fact: "No chat will see it. " + DeletingWords.comesBack
        case .comment: "What it changed stays. " + DeletingWords.comesBack
        case .everythingDeleted: "This can't be undone."
        }
    }
}
