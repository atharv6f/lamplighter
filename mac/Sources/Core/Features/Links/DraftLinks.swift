// The chats, jobs and saved facts linked in a message the owner has not sent, and
// the list an "@" opens over the message box to pick them from. The message
// names each by its link alone: what the model is told of it comes from the
// service.

import LinkRecords
import Observation

/// One chat, job or saved fact linked in a draft.
public struct DraftLink: Sendable, Equatable, Identifiable {
    /// What it is, with its name.
    public let thing: MessageLink
    /// Whether only a private chat may link it.
    public let isPrivate: Bool

    /// Its link, by which the message names it.
    public var id: String { thingLink(thing.thingKind, thing.id) }

    /// One the owner picked.
    init(_ choice: LinkChoice) {
        thing = MessageLink(thingKind: choice.thingKind, id: choice.id, title: choice.title)
        isPrivate = choice.private
    }

    /// An artifact beside the chat.
    init(_ artifact: Artifact) {
        thing = MessageLink(thingKind: .artifact, id: artifact.id.rawValue, title: artifact.title)
        isPrivate = artifact.private
    }

    /// One a sent message links, which the owner is changing. The service
    /// took it in this chat, so nothing is asked about it again.
    init(sent thing: MessageLink) {
        self.thing = thing
        isPrivate = false
    }
}

/// The link of a thing: the text that names it anywhere.
public func thingLink(_ kind: LinkedKind, _ id: String) -> String {
    linkBeginning + kind.rawValue + "/" + id
}

private let linkBeginning = "lamplighter://"

/// The link in a copied text that is one and nothing else, or nil. Whether it
/// leads anywhere is the service's to say.
public func copiedLink(_ text: String) -> String? {
    let words = text.split(whereSeparator: \.isWhitespace)
    guard words.count == 1, words[0].hasPrefix(linkBeginning) else { return nil }
    return String(words[0])
}

/// The links by which a message names what it links, or nil for none.
func linkIds(of links: [DraftLink]) -> [String]? {
    links.isEmpty ? nil : links.map(\.id)
}

/// What one draft links, and the list to pick more from.
@MainActor @Observable public final class DraftLinks {
    /// The things linked, in the order they were picked.
    public private(set) var all: [DraftLink] = []
    /// Whether the last pick was one more than a message can link.
    public private(set) var tooMany = false
    /// Where in the list the highlight is.
    public private(set) var highlighted = 0
    /// What the list offers, once the service answered for what is typed.
    private var offer: Offer?
    /// How many characters of the draft stand after the cursor. Typing leaves
    /// it as it is, so it holds wherever in the draft the owner types.
    public private(set) var afterCursor = 0
    /// Whether the cursor was moved since something was typed.
    private(set) var cursorMoved = false
    /// The draft up to the cursor when the owner closed the list. It opens
    /// again once they type on, or type an "@" somewhere else.
    private var closedAt: String?

    init() {}

    /// Whether one of them is private.
    public var holdsPrivate: Bool { all.contains(where: \.isPrivate) }

    /// Links one more thing. One linked already is not linked twice.
    public func add(_ link: DraftLink) {
        tooMany = false
        guard !all.contains(where: { $0.id == link.id }) else { return }
        guard all.count < Limits.messageLinks else {
            tooMany = true
            return
        }
        all.append(link)
    }

    /// The owner took one out.
    public func remove(_ id: DraftLink.ID) {
        all.removeAll { $0.id == id }
        tooMany = false
    }

    /// Gives what it holds to a message on its way, and starts afresh for the
    /// next one.
    func take() -> [DraftLink] {
        defer {
            putBack([])
            typed(leaving: 0)
            closedAt = nil
        }
        return all
    }

    /// Holds those of a message that was not saved again.
    func putBack(_ back: [DraftLink]) {
        all = back
        tooMany = false
    }

    /// What the list offers for what is typed. Nil while the service has not
    /// answered for it yet.
    public func offered(for typed: String) -> [LinkChoice]? {
        offer?.typed == typed ? offer?.choices : nil
    }

    /// What the list shows: what fits, or while the service is asked what
    /// fitted before, so the list does not blink at each letter.
    public var shown: [LinkChoice] { offer?.choices ?? [] }

    /// The service answered for what is typed, or could not.
    public func offer(_ choices: [LinkChoice], for typed: String) {
        offer = Offer(typed: typed, choices: choices)
        highlighted = 0
    }

    /// The list is gone: the next one starts with nothing.
    public func listGone() {
        offer = nil
        highlighted = 0
    }

    /// The owner pressed Down or Up. The highlight stops at either end.
    public func moveHighlight(by step: Int) {
        highlighted = min(max(highlighted + step, 0), max(shown.count - 1, 0))
    }

    /// The owner typed, or the app wrote for them, and this many characters
    /// stand after the cursor now.
    public func typed(leaving afterCursor: Int) {
        self.afterCursor = afterCursor
        cursorMoved = false
    }

    /// The owner moved the cursor and typed nothing. An "@" the cursor only
    /// passes opens no list, which would take the arrow keys and Return.
    public func moved(leaving afterCursor: Int) {
        guard afterCursor != self.afterCursor else { return }
        self.afterCursor = afterCursor
        cursorMoved = true
    }

    /// Whether the list is closed for a draft up to the cursor.
    func isClosed(at beforeCursor: String) -> Bool { closedAt == beforeCursor }

    /// The owner closed the list.
    func close(at beforeCursor: String) { closedAt = beforeCursor }

    private struct Offer {
        let typed: String
        let choices: [LinkChoice]
    }
}
