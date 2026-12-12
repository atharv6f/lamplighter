// The chats kept in order area's own words: the words of its values and of its states
// that the shared wording does not have.

import Foundation
import LinkRecords
import Words

/// The chats kept in order area's words.
public enum ChatsInOrderWords {
    /// Before the words a search found in a chat that began on the phone.
    public static let startedOnPhone: AppWords = "Started on your phone."

    /// What VoiceOver calls the search page's field.
    public static let searchField: AppWords = "Search"
    /// In the search page's empty field.
    public static let searchPrompt: AppWords = "Search chats, jobs, memory, skills and settings"
    /// Over the app's own pages a search found.
    public static let goTo: AppWords = "Go to"
    /// Before the words a search found in a chat's message.
    public static let quoteOpens: AppWords = "\""
    /// After the words a search found in a chat's message.
    public static let quoteCloses: AppWords = "\""
    /// While the service searches.
    public static let searching: AppWords = "Searching"
    /// When neither a page nor the record holds the words.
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
    /// Goes back, still in safe mode.
    public static let stayInSafeMode: AppWords = "Stay in safe mode"
    /// Under the buttons: what setting aside does to a message.
    public static let setAsideStays: AppWords =
        "A message set aside stays in its chat, marked as set aside, and you can send it again from there."
    /// On the page when the service is not in safe mode, as when another
    /// app left it first.
    public static let notInSafeMode: AppWords = "Lamplighter is not in safe mode."

    /// The label over a group of hits.
    public static func searchGroup(_ kind: SearchKind) -> AppWords {
        switch kind {
        case .chat: "Chats"
        case .job: "Jobs"
        case .fact: "Memory"
        case .skill: "Skills"
        }
    }

    /// A chat's name as the side menu shows it: the name the owner gave it,
    /// else its first words, else the app's own words.
    static func name(of session: Session) -> SideChatName {
        if let name = session.name { return .named(RecordText(name)) }
        if let words = session.firstWords { return .firstWords(words) }
        return .unnamed
    }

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
                "\(parts.day ?? 1) " + AppWords(months[(parts.month ?? 1) - 1])
            let sameYear = parts.year == calendar.component(.year, from: now)
            return sameYear ? date : date + " " + AppWords(parts.year ?? 0)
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
