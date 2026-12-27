// What a chat links and which chats link it, as its page draws them: the
// chips over the owner's messages, and the menu at the page's head. Every
// name here is what the service gives now. A thing that was deleted, or that
// turned private since, is not named: a private chat is never named in an
// ordinary one.

import LinkRecords
import Words

/// What a chip says of a thing a message linked.
public enum LinkChip: Sendable, Equatable {
    /// Its name now, with how many turns a chat gained since its model was
    /// told of it.
    case named(RecordText, newer: Int)
    /// Only what kind of thing it is, while its name is not known.
    case kind(LinkedKind)
    /// It was deleted.
    case deleted(LinkedKind)
    /// It is private now, and this chat isn't.
    case hidden(LinkedKind)
}

/// The chip of a thing a message linked. `now` is what the service says of
/// what the chat links, or nil while it has not said.
public func linkChip(_ link: MessageLink, now: LinkListReturns?) -> LinkChip {
    let kind = link.thingKind
    guard let use = now?.uses.first(where: { $0.thingKind == kind && $0.id == link.id }) else {
        return .kind(kind)
    }
    switch use.state {
    case .there:
        return use.title.map { .named(RecordText($0), newer: use.newerTurns) } ?? .kind(kind)
    case .deleted: return .deleted(kind)
    case .hidden: return .hidden(kind)
    default: return .kind(kind)
    }
}

/// One entry of the menu at a chat's head.
public struct LinkedEntry: Sendable, Equatable {
    /// Its name.
    public let title: RecordText
    /// Its page.
    public let page: Route
}

/// The menu at a chat's head: what the chat links, and where it is linked.
public struct ChatLinksMenu: Sendable, Equatable {
    /// What its messages link.
    public let uses: [LinkedEntry]
    /// The chats that link it.
    public let usedIn: [LinkedEntry]

    /// How many links that is.
    public var count: Int { uses.count + usedIn.count }
}

/// The menu of a chat, or nil for one with no link that leads anywhere.
public func chatLinksMenu(_ links: LinkListReturns?, of session: SessionId) -> ChatLinksMenu? {
    guard let links else { return nil }
    let menu = ChatLinksMenu(
        uses: links.uses.compactMap { entry($0, in: session) },
        usedIn: links.usedIn.compactMap { entry($0, in: session) })
    return menu.count == 0 ? nil : menu
}

private func entry(_ use: LinkInUse, in session: SessionId) -> LinkedEntry? {
    guard let title = use.title,
        let page = linkedPage(use.thingKind, use.id, in: session)
    else { return nil }
    return LinkedEntry(title: RecordText(title), page: page)
}

/// The page of a thing linked in a chat, which an artifact opens beside. Nil
/// for a kind this app does not know.
public func linkedPage(_ kind: LinkedKind, _ id: String, in session: SessionId) -> Route? {
    switch kind {
    case .chat: .chat(SessionId(rawValue: id))
    case .fact: .memoryFact(MemoryId(rawValue: id))
    case .artifact: .artifact(session, ArtifactId(rawValue: id))
    case .job: .job(JobId(rawValue: id))
    default: nil
    }
}

/// What to say before a chat is deleted: which chats link it, and that what
/// they read of it stays there. Nil when none does.
public func usedInBeforeDeleting(_ links: LinkListReturns?) -> JobsLine? {
    let names = (links?.usedIn ?? []).compactMap { $0.title.map { RecordText($0) } }
    guard !names.isEmpty else { return nil }
    return JobsLine(LinksWords.usedInBefore) + namesInALine(names) + LinksWords.staysThere
}

/// What to say before a private chat is made ordinary: which other private
/// chats it links, since what it read of them is sent with it. Nil when none.
@MainActor public func privateChatsRead(_ links: LinkListReturns?, store: Store) -> JobsLine? {
    let names = (links?.uses ?? []).filter {
        $0.thingKind == .chat && store.sessions[SessionId(rawValue: $0.id)]?.private == true
    }.compactMap { $0.title.map { RecordText($0) } }
    guard !names.isEmpty else { return nil }
    return JobsLine(LinksWords.alsoSent) + namesInALine(names) + LinksWords.stop
}
