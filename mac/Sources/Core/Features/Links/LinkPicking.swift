// Picking a chat, a job or a saved fact for a message by typing "@" and part of
// its name. A chat's composer and the home page's, which starts a chat, both
// take a pick. The list sends nothing itself.

import LinkRecords

/// A composer things can be linked in.
@MainActor public protocol LinkPicking: AnyObject {
    /// What the owner typed.
    var draft: String { get set }
    /// What the draft links.
    var links: DraftLinks { get }
    /// The chat the message goes to, which is not offered itself. Nil for one
    /// not yet started.
    var linksInto: SessionId? { get }
}

extension LinkPicking {
    /// What the owner typed after the "@", while the list is open for it.
    public var typedAfterAt: String? {
        linkPickQuery(draft).flatMap { links.isClosed(at: $0) ? nil : $0 }
    }

    /// The owner picked one from the list: the "@" and what was typed after
    /// it leave the draft, and the thing goes with the message. Nothing is
    /// sent.
    public func pick(_ choice: LinkChoice) {
        if let typed = linkPickQuery(draft) { draft.removeLast(typed.count + 1) }
        links.add(DraftLink(choice))
    }

    /// Whether Return is the list's: until the service answered, and then while
    /// something fits. Else it sends the message as it does with no list.
    public var returnPicks: Bool {
        guard let typed = typedAfterAt else { return false }
        return links.offered(for: typed)?.isEmpty != true
    }

    /// The owner pressed Return while the list is open. What the list showed
    /// for fewer letters is not picked by it, as it may not be what is meant.
    public func pickHighlighted() {
        guard let typed = typedAfterAt, let choices = links.offered(for: typed),
            links.highlighted < choices.count
        else { return }
        pick(choices[links.highlighted])
    }

    /// The owner closed the list, and goes on writing.
    public func closeLinkList() {
        if let typed = linkPickQuery(draft) { links.close(at: typed) }
    }

    /// The owner asked for the list by the "+": an "@" at the end of the
    /// draft opens it.
    public func openLinkList() {
        let parted = draft.last.map(\.isWhitespace) ?? true
        draft += parted ? "@" : " @"
    }

    /// Links what a copied link names, as the service says what that is.
    /// Says whether there was anything to link.
    public func link(copied link: String, asking loader: ReadLoader) async -> Bool {
        guard let choice = await loader.linkChoice(for: link), choice.id != linksInto?.rawValue
        else { return false }
        links.add(DraftLink(choice))
        return true
    }
}

extension ReadLoader {
    /// What a link leads to now, or nil when nothing is there. It is asked
    /// for no chat, so a private thing is given too, and the owner can be told
    /// that this is why it can't go in an ordinary chat.
    public func linkChoice(for link: String) async -> LinkChoice? {
        let answer = await client.read(
            Calls.linkFind, LinkFindParams(words: link), apply: { _ in })
        guard case .answered(let found) = answer else { return nil }
        return found.choices.first
    }
}

/// What the read of the list gives it: what fits, nothing when it failed, so
/// Return isn't held, and nil until it answered.
public func linksOffered(_ read: ReadState<LinkFindReturns>) -> [LinkChoice]? {
    switch read {
    case .loaded(let found): found.choices
    case .failed: []
    case .notAsked, .loading: nil
    }
}

/// The most words after an "@" that are still part of a name. More of them are
/// a sentence.
private let mostWordsOfAName = 5

/// What the owner typed after an "@" at the end of the draft, which is when
/// the list opens. The "@" starts a word, so an email address opens none. The
/// name may be of several words. Nil when nothing of it is being typed.
public func linkPickQuery(_ draft: String) -> String? {
    guard let at = draft.lastIndex(of: "@") else { return nil }
    if at > draft.startIndex, !draft[draft.index(before: at)].isWhitespace { return nil }
    let typed = draft[draft.index(after: at)...]
    guard typed.first?.isWhitespace != true, !typed.contains(where: \.isNewline),
        typed.split(separator: " ").count <= mostWordsOfAName
    else { return nil }
    return String(typed)
}
