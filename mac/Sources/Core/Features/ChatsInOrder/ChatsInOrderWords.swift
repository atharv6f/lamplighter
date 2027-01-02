// The chats kept in order area's own words: the words of its values and of its states
// that the shared wording does not have.

import Foundation
import LinkRecords
import Words

/// The chats kept in order area's words.
public enum ChatsInOrderWords {
    /// Beside a chat's name, before the folder it is in, which opens it.
    public static let inFolder: AppWords = "In the folder"
    /// Before the words a search found in a chat that began on the phone.
    public static let startedOnPhone: AppWords = "Started on your phone."
    /// Before them when they are in an earlier version of the chat: the owner
    /// changed a message since.
    static let earlierVersion: AppWords = "Earlier version."

    /// What VoiceOver calls the search page's field.
    public static let searchField: AppWords = "Search"
    /// In the search page's empty field.
    public static let searchPrompt: AppWords = "Search"
    /// The mark in the field that closes the search.
    public static let closeSearch: AppWords = "Close"
    /// Over the app's own pages a search found.
    public static let goTo: AppWords = "Go to"
    /// Before the chat a fact found came from.
    public static let foundFrom: AppWords = "From"
    /// While the service searches.
    public static let searching: AppWords = "Searching"
    /// When neither a page nor anything saved holds the words.
    public static let nothingFound: AppWords = "Nothing found"

    /// Under the heading of the page before leaving safe mode.
    public static let waitingLead: AppWords =
        "They came while Lamplighter was in safe mode, and none of them has run. Run them now, or set them aside so that nothing starts you have forgotten about."
    /// In place of the chat of a waiting message typed on the phone in a
    /// chat with no name.
    public static let fromYourPhone: AppWords = "From your phone"
    /// Leaves safe mode and runs every waiting message.
    public static let runThem: AppWords = "Run them"
    /// Leaves safe mode and runs none of the waiting messages.
    public static let setThemAside: AppWords = "Set them aside"
    /// Leaves safe mode when no message waits: on the band, and on the page.
    public static let leaveSafeMode: AppWords = "Leave safe mode"
    /// Goes back, still in safe mode.
    public static let stayInSafeMode: AppWords = "Stay in safe mode"
    /// Under the buttons: what setting aside does to a message.
    public static let setAsideStays: AppWords =
        "A message set aside stays in its chat, marked as set aside, and you can send it again from there."
    /// On the page when the service is not in safe mode, as when another
    /// app left it first.
    public static let notInSafeMode: AppWords = "Lamplighter is not in safe mode."

    /// The label over a group of hits.
    public static func searchGroup(_ kind: FoundKind) -> AppWords {
        switch kind {
        case .artifact: "Artifacts"
        case .fact: "Memory"
        case .job: "Jobs"
        case .skill: "Skills"
        default: "Chats"
        }
    }

    /// Over what a folder's chats wait for.
    public static let openNow: AppWords = "Open now"
    /// Over a folder's chats.
    public static let folderChats: AppWords = "Chats"
    /// Over the artifacts made in a folder's chats.
    public static let folderArtifacts: AppWords = "Artifacts"
    /// Over the facts that came from a folder's chats.
    public static let folderFacts: AppWords = "What it remembers here"
    /// What VoiceOver calls the folder's menu control.
    public static let moreAboutFolder: AppWords = "More about this folder"
    /// On the page of a folder that was deleted while it was open.
    public static let folderGone: AppWords = "This folder was deleted. Its chats are in the list."
    /// On the page of a folder with no chat in it.
    public static let noChatsYet: AppWords = "No chats yet"
    /// Turns the folder's title into a field.
    public static let rename: AppWords = "Rename"
    /// What VoiceOver calls the field a folder is renamed in.
    public static let folderName: AppWords = "Folder name"
    /// The entry of the folder's menu that deletes it, not its chats.
    public static let deleteFolder: AppWords = "Delete folder"

    /// What VoiceOver calls the switch between the side menu's two lists.
    public static let lists: AppWords = "Lists"
    /// The tooltip of the menu beside the side menu's lists.
    public static let moreAboutChats: AppWords = "More for chats"
    /// In that menu: puts a tick box before every chat.
    public static let selectChats: AppWords = "Select chats"
    /// In a chat's menu: the same, with this one ticked.
    public static let select: AppWords = "Select"
    /// In a folder's menu: the same, with its chats ticked.
    public static let selectItsChats: AppWords = "Select its chats"
    /// Over the chats, how many are ticked.
    public static func selected(_ count: Int) -> AppWords { "\(count) selected" }
    /// Beside that: ticks them all.
    public static let selectAll: AppWords = "Select all"
    /// In the menu beside the lists. It asks first.
    public static let deleteAllChats: AppWords = "Delete all chats"
    /// In a folder's menu. It asks first.
    public static func deleteItsChats(_ count: Int) -> AppWords {
        count == 1 ? "Delete its chat" : "Delete its \(count) chats"
    }
    /// Moves the chats picked to a folder.
    public static let movePicked: AppWords = "Move"
    /// Deletes the chats picked, after one question.
    public static let deletePicked: AppWords = "Delete"
    /// Stops picking.
    public static let stopPicking: AppWords = "Cancel"

    /// Makes a folder: in the menu beside the side menu's lists, and in a
    /// chat's.
    public static let newFolder: AppWords = "New folder"
    /// What VoiceOver calls the field a new folder is named in.
    public static let newFolderName: AppWords = "Name of the new folder"
    /// Under the field a new folder is named in.
    public static let namingHint: AppWords = "Return to save. Esc to cancel."

    /// Over the places a chat's replies can go, in its menu.
    public static let repliesGoTo: AppWords = "Replies go to"
    /// The Mac, as a chat's reply place.
    public static let thisMac: AppWords = "This Mac"
    /// The phone, as a chat's reply place.
    public static let yourPhone: AppWords = "Your phone"
    /// What VoiceOver calls the field a chat is renamed in.
    public static let chatName: AppWords = "Name of this chat"
    /// Under that field, when the name could not be sent.
    public static let nameNotSaved: AppWords = "Not saved. Lamplighter isn't connected."
    /// The entry of a chat's menu that opens the folders, and the way back
    /// from them.
    public static let moveToFolder: AppWords = "Move to folder"
    /// The entry that takes a chat out of its folder.
    public static let takeOutOfFolder: AppWords = "Take out of folder"
    /// The bar above the composer while a chat's replies go to the phone.
    public static let repliesGoToPhone: AppWords = "Replies to this chat go to your phone."
    /// Moves the chat's replies to this Mac.
    public static let carryOnHere: AppWords = "Carry on here"
    /// Takes back a message kept in safe mode.
    public static let takeItBack: AppWords = "Take it back"
    /// What VoiceOver calls the control that closes a chat's side panel.
    public static let closePanel: AppWords = "Close"
    /// The tooltip of that close control.
    public static let closePanelTip: AppWords = "Close this panel"

    /// The entry of an open chat's menu that deletes it.
    public static let deleteThisChat: AppWords = "Delete this chat"
    /// Said when the owner is asked while the chat's first message waits, so
    /// nothing in it is saved to delete yet.
    public static let deleteOnceSaved: AppWords =
        "This chat can be deleted once its first message is saved."
    /// Over the field that holds the folder an export is written in.
    public static let exportTo: AppWords = "Export to"
    /// What VoiceOver calls that field.
    public static let exportFolder: AppWords = "Folder for the export"
    /// The entry of the chat's menu that exports it, and the panel's heading.
    public static let exportThisChat: AppWords = "Export this chat"
    /// The control that exports the chat.
    public static let export: AppWords = "Export"
    /// Before the path an export was written to.
    public static let exportedTo: AppWords = "Exported to"

    /// The kinds of session listed as chats: the same the side menu lists. A
    /// job's sessions are under "Jobs", and a helper under the chat that
    /// started it.
    static let listedKinds: Set<SessionKind> = [.chat, .coding, .review]

    /// The day a moment fell on, as a list of chats says it from the owner's
    /// day now: "Today", "Yesterday", the weekday within the last week, and
    /// the date before that, with its year when it is not this year's. A
    /// moment after now, from a clock a little ahead, is today.
    public static func day(of moment: Date, now: Date, in zone: DrawingZone) -> AppWords {
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = zone.zone
        let daysAgo =
            calendar.dateComponents(
                [.day], from: calendar.startOfDay(for: moment), to: calendar.startOfDay(for: now)
            ).day ?? 0
        switch daysAgo {
        case ...0: return "Today"
        case 1: return "Yesterday"
        case 2...6:
            return AppWords(weekdays[calendar.component(.weekday, from: moment) - 1])
        default:
            let parts = calendar.dateComponents([.year, .month, .day], from: moment)
            let date: AppWords =
                AppWords(months[(parts.month ?? 1) - 1]) + " \(parts.day ?? 1)"
            let sameYear = parts.year == calendar.component(.year, from: now)
            return sameYear ? date : date + ", " + AppWords(parts.year ?? 0)
        }
    }
}

/// Sunday first, as the calendar counts them.
private let weekdays: [StaticString] = [
    "Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday",
]

private let months: [StaticString] = [
    "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
]
