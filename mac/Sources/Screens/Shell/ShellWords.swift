// The words the shell writes itself: the window's frame around every page,
// and its side menu.

import Core
import Words

/// The shell's words.
enum ShellWords {
    /// In place of a route this service or this build cannot draw: the
    /// interface's own phrase for this state.
    static let needsNewer: AppWords = "This needs a newer Lamplighter"

    /// The app's name, at the top of the side menu.
    static let appName: AppWords = "Lamplighter"
    static let newChat: AppWords = "New chat"
    static let search: AppWords = "Search"
    static let settings: AppWords = "Settings"
    /// The heading over the chats.
    static let chats: AppWords = "Chats"
    /// In place of the chats when there are none yet.
    static let noChatsYet: AppWords = "No chats yet"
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
