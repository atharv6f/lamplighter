// The words of every deletion: the entry and the button that ask for one,
// the question, and what goes for good and what stays.

import Words

/// The words of deleting something.
public enum DeletingWords {
    /// The entry of a row's menu, the button on a page, and the yes to the
    /// question.
    public static let delete: AppWords = "Delete"
    /// The way out of the question, which deletes nothing.
    public static let cancel: AppWords = "Cancel"
    /// The tooltip of a row's three dots.
    public static let more: AppWords = "More"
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
        case .job: "Delete this job?"
        case .jobDraft(_, isChange: false): "Delete this unsaved job?"
        case .jobDraft(_, isChange: true): "Delete this unsaved change?"
        case .folder: "Delete this folder?"
        case .skill: "Delete this skill?"
        case .fact: "Delete this fact?"
        }
    }

    /// What goes for good, and what stays.
    public var consequence: AppWords {
        switch self {
        case .chat:
            // The folder is `chatDeleteFirstFolder`, which a test holds to it.
            "This can't be undone, and neither can the changes the chat made to files. The files and its memories stay, and a copy of the chat goes to ~/lamplighter-handtest-exports."
        case .job: "It won't run again. This can't be undone. The chats of its past runs stay."
        case .jobDraft(_, isChange: false): "This can't be undone."
        case .jobDraft(_, isChange: true): "The job stays as it is."
        case .folder(_, chats: 0): "It has no chats."
        case .folder(_, chats: 1): "Its chat is kept and goes back to the list."
        case .folder(_, let chats): "Its \(chats) chats are kept and go back to the list."
        case .skill: "Lamplighter won't use it any more. Its text stays in the history."
        case .fact:
            "No chat will see it again. The line stays on this Mac, out of use."
        }
    }
}
