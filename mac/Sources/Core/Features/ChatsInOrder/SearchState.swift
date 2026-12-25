// The search page: the app's own pages whose names hold the words, then what
// `search.find` found in the saved record, in groups by what it is. Nothing
// about a search leaves the Mac or is saved. A hit opens where it was found:
// a chat around the item the words are in, or the page of a job, a fact or a
// skill. A hit or a page whose route the gate refuses is left out, as any
// control that leads to a refused route is.

import Foundation
import LinkRecords
import Words

/// What the search page draws under its field.
public struct SearchState: Sendable, Equatable {
    /// The app's own pages whose names hold every word, in the table's order.
    public let goTo: [SearchPage]
    /// What the service found.
    public let found: SearchFound
}

/// What the service found for the words, or where its read stands.
public enum SearchFound: Sendable, Equatable {
    /// No words yet, so nothing was asked.
    case nothingAsked
    /// The read is on its way.
    case searching
    /// The read failed: "This could not be read", with "Try again".
    case failed
    /// The hits, in groups in the canvas's order. Empty groups are left out.
    case groups([SearchGroup])
}

/// One group of hits: "Chats", "Jobs", "Memory" or "Skills".
public struct SearchGroup: Sendable, Equatable {
    /// What the hits in it are.
    public let kind: SearchKind
    /// The hits, best first, as the service gave them.
    public let hits: [SearchHitRow]
}

/// What a hit is, in the order the page groups them.
public enum SearchKind: Sendable, Hashable, CaseIterable {
    case chat, job, fact, skill

    /// The contract's name for it in `SearchHit.what`.
    var what: String {
        switch self {
        case .chat: "session"
        case .job: "job"
        case .fact: "fact"
        case .skill: "skill"
        }
    }
}

/// A hit as the page draws it.
public struct SearchHitRow: Sendable, Equatable {
    /// What stands on its first line.
    public let title: SearchTitle
    /// What is said before the words found: that they are in an earlier
    /// version of the chat, or that the chat began on the phone.
    public let before: AppWords?
    /// The words found in their surroundings. Nil for a fact, whose words
    /// are its title.
    public let line: MarkedText?
    /// The day it was saved, at the right.
    public let day: AppWords?
    /// Whether it is from a private chat or job, which a lock shows.
    public let isPrivate: Bool
    /// Where a press on it goes.
    public let opens: SearchOpening
}

/// The first line of a hit.
public enum SearchTitle: Sendable, Equatable {
    /// A chat, by the name the side menu shows.
    case chat(SideChatName)
    /// A job or a skill, by its name.
    case name(RecordText)
    /// A fact, by the words found in it.
    case found(MarkedText)
}

/// Where a hit opens.
public enum SearchOpening: Sendable, Equatable {
    /// The chat, at the stretch around the item the words are in. Nil opens
    /// the chat at its newest, for a hit the service gave no item for. The
    /// word is the one the service looked for in the item: the first typed.
    case chat(SessionId, around: ItemId?, word: String? = nil)
    /// A page of its own.
    case page(Route)

    /// The route this opens.
    public var route: Route {
        switch self {
        case .chat(let session, let around?, let word): .chatAround(session, around, word: word)
        case .chat(let session, nil, _): .chat(session)
        case .page(let route): route
        }
    }
}

/// The search page for the words typed and the read's answer. `opens`
/// says whether the gate opens a route.
@MainActor public func searchState(
    words: String, answer: ReadState<SearchFindReturns>, store: Store, now: Date,
    zone: DrawingZone, opens: (Route) -> Bool
) -> SearchState {
    let looked = searchWords(words)
    guard !looked.isEmpty else { return SearchState(goTo: [], found: .nothingAsked) }
    let pages = searchPages.filter { page in
        looked.allSatisfy { page.name.text.lowercased().contains($0) } && opens(page.route)
    }
    return SearchState(
        goTo: pages,
        found: found(answer, word: looked[0], store: store, now: now, zone: zone, opens: opens))
}

/// The chats the hits name that the store does not hold, in the hits'
/// order, so each is read and its hit named as the side menu names it. A
/// chat in a folder the side menu has not opened is not in the store.
@MainActor public func searchChatsToRead(
    _ answer: ReadState<SearchFindReturns>, store: Store
) -> [SessionId] {
    guard case .loaded(let found) = answer else { return [] }
    var missing: [SessionId] = []
    for hit in found.hits where hit.what == SearchKind.chat.what {
        let session = SessionId(rawValue: hit.id)
        if store.sessions[session] == nil, !missing.contains(session) {
            missing.append(session)
        }
    }
    return missing
}

/// What `search.find` is asked for the typed text: its words with one
/// space between them. Nil when there are no words, so nothing is asked.
public func searchParams(_ typed: String) -> SearchFindParams? {
    let looked = searchWords(typed)
    return looked.isEmpty ? nil : SearchFindParams(words: looked.joined(separator: " "))
}

/// Each word of the typed text, lowered, with the spaces around and between
/// them dropped.
func searchWords(_ typed: String) -> [String] {
    typed.lowercased().split(whereSeparator: \.isWhitespace).map(String.init)
}

@MainActor private func found(
    _ answer: ReadState<SearchFindReturns>, word: String, store: Store, now: Date,
    zone: DrawingZone,
    opens: (Route) -> Bool
) -> SearchFound {
    switch answer {
    case .notAsked, .loading: return .searching
    case .failed: return .failed
    case .loaded(let found):
        let rows = found.hits.compactMap { hit in
            row(of: hit, word: word, store: store, now: now, zone: zone)
        }.filter { opens($0.row.opens.route) }
        let groups = SearchKind.allCases.compactMap { kind -> SearchGroup? in
            let hits = rows.filter { $0.kind == kind }.map(\.row)
            return hits.isEmpty ? nil : SearchGroup(kind: kind, hits: hits)
        }
        return .groups(groups)
    }
}

/// The one thing said before a chat's hit, the first that holds. That the chat
/// no longer goes on from the words matters more than where it began.
private func said(before hit: SearchHit, in chat: Session?) -> AppWords? {
    if hit.replaced == true { return ChatsInOrderWords.earlierVersion }
    return chat?.beganOn == .phone ? ChatsInOrderWords.startedOnPhone : nil
}

/// The row of a hit, with its kind. A hit of a kind this app does not know
/// is left out, as the contract's growth rules ask.
@MainActor private func row(
    of hit: SearchHit, word: String, store: Store, now: Date, zone: DrawingZone
)
    -> (kind: SearchKind, row: SearchHitRow)?
{
    guard let kind = SearchKind.allCases.first(where: { $0.what == hit.what }) else {
        return nil
    }
    let day = hit.at.map { ChatsInOrderWords.day(of: $0.date, now: now, in: zone) }
    let row: SearchHitRow
    switch kind {
    case .chat:
        let session = store.sessions[SessionId(rawValue: hit.id)]
        row = SearchHitRow(
            title: .chat(session.map(chatName) ?? .unnamed),
            before: said(before: hit, in: session),
            line: hit.line, day: day, isPrivate: hit.private,
            opens: .chat(
                SessionId(rawValue: hit.id), around: hit.item, word: hit.item.map { _ in word }))
    case .job:
        row = named(hit, day: day, opens: .job(JobId(rawValue: hit.id)))
    case .skill:
        row = named(hit, day: day, opens: .skill(SkillName(rawValue: hit.id)))
    case .fact:
        row = SearchHitRow(
            title: .found(hit.line), before: nil, line: nil, day: day, isPrivate: hit.private,
            opens: .page(.memoryFact(MemoryId(rawValue: hit.id))))
    }
    return (kind, row)
}

private func named(_ hit: SearchHit, day: AppWords?, opens route: Route) -> SearchHitRow {
    SearchHitRow(
        title: .name(RecordText(hit.id)), before: nil, line: hit.line, day: day,
        isPrivate: hit.private, opens: .page(route))
}
