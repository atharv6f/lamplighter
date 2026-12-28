// The search: the app's own pages whose names hold the words, then what
// `search.find` found in the saved things, in groups by what they are. Nothing
// about a search leaves the Mac or is saved. A hit opens where it was found:
// a chat or a job's run around the item the words are in, an artifact, or the
// page of a job, a fact or a skill. A hit or a page whose route the gate refuses is left out, as any
// control that leads to a refused route is.

import Foundation
import LinkRecords
import Words

/// What the search draws under its field.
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

/// One group of hits, such as "Chats".
public struct SearchGroup: Sendable, Equatable {
    /// What the hits in it are.
    public let kind: FoundKind
    /// The hits, best first, as the service gave them.
    public let hits: [SearchHitRow]
}

/// What a search finds, in the order the groups stand.
let searchKinds: [FoundKind] = [.chat, .artifact, .fact, .job, .skill]

/// A hit as the search draws it.
public struct SearchHitRow: Sendable, Equatable {
    /// What stands on its first line.
    public let title: SearchTitle
    /// What is said of it on its second line, before any words found.
    public let about: SearchAbout?
    /// The words found in their surroundings. Nil when the title holds them.
    public let line: MarkedText?
    /// The day it was saved, at the right.
    public let day: AppWords
    /// Where a press on it goes.
    public let opens: Route
}

/// The first line of a hit.
public enum SearchTitle: Sendable, Equatable {
    /// A chat, by the name the side menu shows.
    case chat(SideChatName)
    /// A skill, by its name.
    case name(RecordText)
    /// An artifact's title, a job's name, or a fact.
    case text(MarkedText)
}

/// What a hit says of the thing it found.
public enum SearchAbout: Sendable, Equatable {
    /// The app's own words: an artifact's kind, that the words are in an
    /// earlier version of the chat, or that the chat began on the phone.
    case words(AppWords)
    /// The chat a fact came from.
    case from(SideChatName)
}

/// The search for the words typed and the read's answer. `opens`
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
/// order, so each is read and named as the side menu names it. A chat in a
/// folder the side menu has not opened is not in the store.
@MainActor public func searchChatsToRead(
    _ answer: ReadState<SearchFindReturns>, store: Store
) -> [SessionId] {
    guard case .loaded(let found) = answer else { return [] }
    var missing: [SessionId] = []
    for chat in found.hits.compactMap(chatNamed) where store.sessions[chat] == nil {
        if !missing.contains(chat) { missing.append(chat) }
    }
    return missing
}

/// The chat whose name a hit's row shows.
private func chatNamed(by hit: SearchHit) -> SessionId? {
    switch hit.what {
    case .chat: SessionId(rawValue: hit.id)
    case .fact: hit.session
    default: nil
    }
}

/// The most characters the service takes in one search.
let mostSearched = 256

/// What `search.find` is asked for the typed text: its words with one
/// space between them, and no more of a long paste than it takes. Nil when
/// there are no words, so nothing is asked.
public func searchParams(_ typed: String) -> SearchFindParams? {
    let looked = searchWords(typed)
    guard !looked.isEmpty else { return nil }
    let words = looked.joined(separator: " ").unicodeScalars.prefix(mostSearched)
    return SearchFindParams(words: String(String.UnicodeScalarView(words)))
}

/// Each word of the typed text, lowered, with the spaces around and between
/// them dropped.
public func searchWords(_ typed: String) -> [String] {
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
        let groups = searchKinds.compactMap { kind -> SearchGroup? in
            let hits = found.hits.filter { $0.what == kind }.map { hit in
                row(of: hit, word: word, store: store, day: day(hit, now: now, zone: zone))
            }.filter { opens($0.opens) }
            return hits.isEmpty ? nil : SearchGroup(kind: kind, hits: hits)
        }
        return .groups(groups)
    }
}

private func day(_ hit: SearchHit, now: Date, zone: DrawingZone) -> AppWords {
    ChatsInOrderWords.day(of: hit.at.date, now: now, in: zone)
}

/// The row of a hit of a kind in `searchKinds`. One of a kind this app does
/// not know is never asked for, as the contract's growth rules ask.
@MainActor private func row(
    of hit: SearchHit, word: String, store: Store, day: AppWords
) -> SearchHitRow {
    let title: SearchTitle
    var line = hit.line
    var about: SearchAbout?
    switch hit.what {
    case .chat:
        let chat = store.sessions[SessionId(rawValue: hit.id)]
        title = .chat(chat.map(chatName) ?? .unnamed)
        about = said(of: hit, in: chat).map(SearchAbout.words)
    case .fact:
        title = hit.line.map(SearchTitle.text) ?? .name(RecordText(hit.id))
        line = nil
        let chat = hit.session.flatMap { store.sessions[$0] }
        about = chat.map { .from(chatName($0)) }
    default:
        title = hit.name.map(SearchTitle.text) ?? .name(RecordText(hit.id))
        if line == nil {
            about = hit.artifactType.flatMap(ArtifactWords.kind).map(SearchAbout.words)
        }
    }
    return SearchHitRow(
        title: title, about: about, line: line, day: day,
        opens: opening(of: hit, word: word))
}

/// The one thing said before a chat's hit, the first that holds. That the chat
/// no longer goes on from the words matters more than where it began.
private func said(of hit: SearchHit, in chat: Session?) -> AppWords? {
    if hit.replaced == true { return ChatsInOrderWords.earlierVersion }
    return chat?.beganOn == .phone ? ChatsInOrderWords.startedOnPhone : nil
}

/// Where a hit opens. `word` is the one the service looked for in an item: the
/// first typed.
private func opening(of hit: SearchHit, word: String) -> Route {
    switch hit.what {
    case .chat:
        let chat = SessionId(rawValue: hit.id)
        return hit.item.map { .chatAround(chat, $0, word: word) } ?? .chat(chat)
    case .artifact:
        let artifact = ArtifactId(rawValue: hit.id)
        return hit.session.map { .artifact($0, artifact) } ?? .artifactAlone(artifact)
    case .fact: return .memoryFact(MemoryId(rawValue: hit.id))
    case .skill: return .skill(SkillName(rawValue: hit.id))
    default:
        // Found in one of the job's runs, it opens there.
        if let run = hit.session, let item = hit.item {
            return .chatAround(run, item, word: word)
        }
        return .job(JobId(rawValue: hit.id))
    }
}

extension SearchState {
    /// Where each row leads, from the top: the pages, then every hit.
    public var openings: [Route] {
        guard case .groups(let groups) = found else { return goTo.map(\.route) }
        return goTo.map(\.route) + groups.flatMap(\.hits).map(\.opens)
    }
}
