// What a search left out, since it is kept on this Mac and the chat's model
// isn't on it. The model is told nothing of it. The owner sees how much it
// was, and can open the names and bring one into the chat.

import LinkRecords
import Words

/// What the steps of a row left out.
public struct LeftOut: Sendable, Equatable {
    /// "Left out: 2 chats and 1 memory on this Mac".
    public let words: AppWords
    /// Each thing once, in the order it was passed over.
    public let things: [LeftOutThing]

    /// What these steps left out, or nil when they left out nothing.
    init?(_ steps: [StepItem]) {
        var things: [LeftOutThing] = []
        for thing in steps.flatMap({ $0.leftOut ?? [] })
        where !things.contains(where: { $0.kind == thing.kind && $0.id == thing.id }) {
            things.append(thing)
        }
        guard !things.isEmpty else { return nil }
        self.things = things
        words = LeftOutWords.count(things)
    }
}

extension DraftLink {
    /// One the owner brings into the chat, as a link of the next message. Nil
    /// for a kind that a message can't link.
    public init?(_ left: LeftOutThing) {
        let kind: LinkedKind
        switch left.kind {
        case .chat: kind = .chat
        case .fact: kind = .fact
        case .job: kind = .job
        case .artifact: kind = .artifact
        default: return nil
        }
        self.init(kept: MessageLink(thingKind: kind, id: left.id, title: left.title.text))
    }
}

extension OpenChat {
    /// Whether the owner can let this chat use a thing that was left out: it has
    /// a way in, and the next message doesn't hold it yet.
    public func canUse(_ left: LeftOutThing) -> Bool {
        if left.kind == .file { return !draft.contains(Self.naming(left)) }
        guard let link = DraftLink(left) else { return false }
        return !links.all.contains { $0.id == link.id }
    }

    /// Puts a thing that was left out in the next message. A file is let in by
    /// its name in the owner's own words, so its name goes where they type.
    public func use(_ left: LeftOutThing) {
        if left.kind == .file {
            let gap = draft.isEmpty || draft.last?.isWhitespace == true ? "" : " "
            draft += gap + Self.naming(left) + " "
        } else if let link = DraftLink(left) {
            links.add(link)
        }
    }

    private static func naming(_ file: LeftOutThing) -> String {
        let name = file.title.text
        // One with no dot in it reads as any word, so the service asks for the
        // word "file" beside it.
        return name.contains(where: { "./".contains($0) }) ? name : "the file " + name
    }
}

/// The words about what was left out.
public enum LeftOutWords {
    /// Opens the names.
    public static let show: AppWords = "Show"
    /// Closes them.
    public static let hide: AppWords = "Hide"
    /// Beside a name: puts it in the next message.
    public static let useHere: AppWords = "Use in this chat"

    /// The service names at most this many files at one step.
    private static let mostFiles = 100

    static func count(_ things: [LeftOutThing]) -> AppWords {
        let kinds: [(LeftOutKind, one: AppWords, more: AppWords)] = [
            (.chat, " chat", " chats"), (.job, " job", " jobs"),
            (.fact, " memory", " memories"), (.artifact, " artifact", " artifacts"),
            (.file, " file", " files"),
        ]
        var counted = kinds.compactMap { kind, one, more -> AppWords? in
            let count = things.count { $0.kind == kind }
            let orMore: AppWords = kind == .file && count >= mostFiles ? " or more" : ""
            return count == 0 ? nil : countWords(count) + orMore + (count == 1 ? one : more)
        }
        let others = things.count { thing in !kinds.contains { $0.0 == thing.kind } }
        if others > 0 { counted.append(countWords(others) + " more") }
        let last = counted.removeLast()
        let before = AppWords.joined(counted, separator: ", ")
        return "Left out: " + (counted.isEmpty ? last : before + " and " + last) + " on this Mac"
    }
}
