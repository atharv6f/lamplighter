// The words the shell writes itself: the window's frame around every page,
// and its side menu.

import Core
import Words

/// The shell's words.
enum ShellWords {
    /// In place of a route this build has no page for.
    static let needsNewerApp: AppWords = "This needs a newer Lamplighter app"
    /// In place of a route the service on this Mac does not offer. The
    /// interface's phrase for this state, "This needs a newer Lamplighter",
    /// says a newer one exists, and there may be none yet.
    static let notOfferedHere: AppWords = "Lamplighter on this Mac does not offer this yet"

    /// The words of a page the gate shut.
    static func shut(_ why: RouteShut) -> AppWords {
        switch why {
        case .notInThisApp: needsNewerApp
        case .notOfferedHere: notOfferedHere
        }
    }

    /// The app's name, at the top of the side menu.
    static let appName: AppWords = "Lamplighter"
    static let newChat: AppWords = "New chat"
    static let search: AppWords = "Search"
    static let settings: AppWords = "Settings"
    /// The heading over the chats.
    static let chats: AppWords = "Chats"
    /// In place of the chats when there are none yet.
    static let noChatsYet: AppWords = "No chats yet"
    /// In place of the chats while their first page is on its way.
    static let readingChats: AppWords = "Reading your chats"
    /// What VoiceOver says for a private chat's lock.
    static let privateChat: AppWords = "Private"
    /// What VoiceOver says for the dot of a chat or a place asking the owner.
    static let isAsking: AppWords = "Is asking you something"
    /// The same, for the grey dot saved when the service stopped.
    static let wasAsking: AppWords = "Was asking you something when Lamplighter stopped"
    /// Before a text from outside that stands on one line in a row.
    static let fromOutside: AppWords = "From outside"
    /// A chat with neither a name nor first words. Not drawn.
    static let unnamedChat: AppWords = "Chat with no name"

    /// A place of the side menu, as its row says it.
    static func place(_ place: SidePlace) -> AppWords {
        switch place {
        case .activity: "Activity"
        case .jobs: "Jobs"
        case .memory: "Memory"
        case .skills: "Skills"
        case .connections: "Connections"
        case .developer: "Developer"
        }
    }
}
