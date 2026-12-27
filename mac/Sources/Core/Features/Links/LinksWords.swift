// The words about things linked in a chat.

import Foundation
import LinkRecords
import Words

/// The words about what is linked.
public enum LinksWords {
    /// In the list an "@" opens, when nothing has that name.
    public static let nothingFits: AppWords = "Nothing with that name"
    /// On a thing linked in a draft: takes it out.
    public static let remove: AppWords = "Remove"
    /// In the menu of the "+": files, or a chat, a job, a saved fact or an artifact.
    public static let addFiles: AppWords = "Files"
    /// In the same menu.
    public static let addLink: AppWords = "Chat, job, memory or artifact"
    /// The "+" with that menu.
    public static let add: AppWords = "Add"
    /// Under a draft that links something private in an ordinary chat.
    public static let isPrivate: AppWords = " is private"
    /// The same in the first message of a chat, which starts private then.
    public static let isPrivateSoIsThis: AppWords = " is private, so this chat will be too"
    /// Beside the first: what lets the message go.
    public static let makePrivate: AppWords = "Make this chat private"
    /// Over what the chat links, in the menu at its head.
    public static let uses: AppWords = "Uses"
    /// Over the chats that link it.
    public static let usedIn: AppWords = "Used in"
    /// Starts a new chat with this one linked in it.
    public static let useInNewChat: AppWords = "Use in a new chat"
    /// Copies the chat's link.
    public static let copyLink: AppWords = "Copy link"
    /// In the question before a chat is deleted, before the names of the
    /// chats that link it.
    public static let usedInBefore: AppWords = "Used in "
    /// After them.
    public static let staysThere: AppWords = ". What was read there stays."
    /// In the card before Private is turned off, before the names of the
    /// private things the chat links.
    public static let alsoSent: AppWords = "That includes what it read of "
    /// After them.
    public static let stop: AppWords = "."

    /// At a chat's head: "1 link", "2 links".
    public static func count(_ links: Int) -> AppWords {
        countWords(links) + (links == 1 ? " link" : " links")
    }

    /// On a chat's chip: "2 newer messages".
    public static func newer(_ turns: Int) -> AppWords {
        countWords(turns) + (turns == 1 ? " newer message" : " newer messages")
    }

    /// When more things were picked than a message can link.
    public static let tooMany: AppWords =
        "A message can link \(countWords(Limits.messageLinks)) things"

    /// A thing with no name to show.
    public static func thing(_ kind: LinkedKind) -> AppWords {
        switch kind {
        case .fact: "A saved memory"
        case .artifact: "An artifact"
        case .job: "A job"
        default: "A chat"
        }
    }

    /// One that was deleted.
    public static func deleted(_ kind: LinkedKind) -> AppWords {
        switch kind {
        case .fact: "A deleted memory"
        case .artifact: "A deleted artifact"
        case .job: "A deleted job"
        default: "A deleted chat"
        }
    }

    /// One that is private now.
    public static func hidden(_ kind: LinkedKind) -> AppWords {
        switch kind {
        case .fact: "A private memory"
        case .artifact: "A private artifact"
        case .job: "A private job"
        default: "A private chat"
        }
    }

    /// Under a name in the list: "Chat, today", "Artifact, today", "Job" or "From Memory".
    public static func detail(of choice: LinkChoice, now: Date, in zone: DrawingZone) -> AppWords {
        switch choice.thingKind {
        case .fact: "From Memory"
        case .job: "Job"
        case .artifact: "Artifact, " + skillsDay(choice.at.date, now: now, in: zone)
        default: "Chat, " + skillsDay(choice.at.date, now: now, in: zone)
        }
    }
}
