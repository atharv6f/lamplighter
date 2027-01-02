// What the side menu shows: the lamp, the places, and the two lists that take
// turns under them: the chats, filed in their folders or not, and what needs
// the owner. It is built from the stores each
// time what it read changes, and keeps nothing. While the service is not up,
// what it shows is what the main store held when the service stopped, and the
// chats come from the reader's store when the reader runs.

import Foundation
import LinkRecords
import Words

/// A place of the side menu, in the canvas's order.
public enum SidePlace: Sendable, Hashable, CaseIterable {
    case jobs, artifacts, memory, skills, connections
}

/// The row of the side menu whose page is shown now.
public enum SideRow: Sendable, Hashable {
    /// The app's name with the lamp, which opens the status.
    case brand
    case newChat
    /// The search's icon beside the app's name.
    case search
    /// A line of what needs the owner.
    case needsYou(NeedsYouPlace)
    case place(SidePlace)
    case folder(FolderId)
    case chat(SessionId)
    case settings
}

/// A chat's name in the side menu.
public enum SideChatName: Sendable, Equatable {
    /// The name the owner gave it.
    case named(RecordText)
    /// No name yet: the start of its first message.
    case firstWords(MarkedText)
    /// Neither, so the app's own words stand in.
    case unnamed
}

/// A chat as the side menu lists it.
public struct SideChat: Sendable, Equatable {
    /// The chat.
    public let id: SessionId
    /// Its name, as the row shows it.
    public let name: SideChatName
    /// Whether it needs the owner. It stands among what needs them as well.
    public let asking: Bool
}

/// A folder of chats, with its chats listed while it is open.
public struct SideFolder: Sendable, Equatable {
    /// The folder.
    public let id: FolderId
    /// Its name.
    public let name: RecordText
    /// Whether it is open, with its chats under it.
    public let isOpen: Bool
    /// Its chats while it is open, and only those that stay listed while it
    /// is closed.
    public let chats: [SideChat]
    /// Every chat in it, open or not, the most recent first.
    public let everyChat: [SessionId]
    /// Whether a chat in it that isn't listed now needs the owner, so that a
    /// closed folder doesn't hide it.
    public let hidesAsking: Bool
}

/// The lists that take turns under the places.
public enum SideList: Sendable, Hashable {
    case chats, needsYou
}

/// The side menu, as one value.
public struct SideMenuState: Sendable, Equatable {
    /// The lamp beside the app's name.
    public let lamp: Lamp
    /// False while the service is not up: what needs the owner is what was
    /// saved when it stopped, its dots drawn in grey.
    public let live: Bool
    /// The row whose page is shown while the chats are listed, if the page
    /// has one.
    public let here: SideRow?
    /// The row of that page among what needs the owner, if it is there.
    public let hereAmongNeeds: SideRow?
    /// What needs the owner, the most urgent first. A chat keeps its place
    /// among the chats as well.
    public let needsYou: [NeedsYouRow]
    /// The places listed, in order.
    public let places: [SidePlace]
    /// The folders, by name.
    public let folders: [SideFolder]
    /// The chats in no folder, the most recent first.
    public let chats: [SideChat]
    /// Every chat, in a folder or not, the most recent first: what is picked
    /// from.
    public let everyChat: [SideChat]
    /// Whether that is all of them: the chats were read to the last page.
    /// Until then "all chats" would leave some out.
    public let hasEveryChat: Bool
    /// Whether the chats are listed: the store they come from lists
    /// `sessions`.
    public let showsChats: Bool
    /// How the read of the chats stands.
    public let chatsRead: ChatsRead
    /// Whether the folders are listed: the main store lists `folders`.
    public let showsFolders: Bool
    /// The rows whose page the gate refuses, drawn disabled so the menu does
    /// not jump as the service grows.
    public let closed: Set<SideRow>

    /// The row marked as the open page's while this list is shown. What needs
    /// the owner is marked there, and not the place its page belongs to.
    public func here(in list: SideList) -> SideRow? {
        list == .needsYou ? hereAmongNeeds ?? here : here
    }
}

/// How the read of the chats stands, for what the menu says under "Chats"
/// when it has no rows to show.
public enum ChatsRead: Sendable, Equatable {
    /// The store holds what was read: no rows means "No chats yet".
    case held
    /// The first page is on its way, so no rows means nothing yet, and the
    /// menu does not say there are no chats.
    case loading
    /// The read failed: "This could not be read", with "Try again".
    case failed
}

/// Where the side menu reads from.
public struct SideMenuSources {
    /// The main store: what needs the owner, and the folders.
    public let main: Store
    /// The store the chats are listed from: the main store's, or the
    /// reader's while the reader runs.
    public let chats: Store
    /// How that store's source's read of the chats stands. A source that
    /// never asked, such as a picture's, holds what its store holds.
    public let chatsRead: ReadState<PagedList<InTheStore>>

    /// The two stores, and the read that fills the chats.
    public init(main: Store, chats: Store, chatsRead: ReadState<PagedList<InTheStore>>) {
        self.main = main
        self.chats = chats
        self.chatsRead = chatsRead
    }
}

/// Builds the side menu from its stores, the time now, the lamp, the route
/// shown, the chats that stay listed when their folder closes, and whether the
/// gate opens a route.
@MainActor public func sideMenuState(
    from sources: SideMenuSources, now: Date, lamp: Lamp, live: Bool,
    route: Route,
    staying: Set<SessionId> = [], opens: (Route) -> Bool
) -> SideMenuState {
    let needsYou = needsYouRows(sources.main, now: now)
    let asking = Set(needsYou.map(\.place))
    let every = inListOrder(
        sources.chats.sessions.values.filter { listedKinds.contains($0.sessionKind) })
    let open = openFolder(route, sessions: sources.chats.sessions)
    let folders = foldersInOrder(sources.main).map { folder in
        let inside = every.filter { $0.folder == folder.id }
        let listed = inside.filter { folder.id == open || staying.contains($0.id) }
        let hidden = Set(inside.map(\.id)).subtracting(listed.map(\.id))
        return SideFolder(
            id: folder.id, name: RecordText(folder.name), isOpen: folder.id == open,
            chats: sideChats(listed, asking: asking),
            everyChat: inside.map(\.id),
            hidesAsking: hidden.contains { asking.contains(.chat($0)) })
    }
    let filed = Set(folders.map(\.id))
    let places = SidePlace.allCases
    let fixedRows = [SideRow.brand, .newChat, .search, .settings] + places.map(SideRow.place)
    return SideMenuState(
        lamp: lamp, live: live,
        here: sideRow(of: route),
        hereAmongNeeds: rowAmongNeeds(route, asking),
        needsYou: needsYou,
        places: places,
        folders: folders,
        chats: sideChats(
            every.filter { $0.folder.map { !filed.contains($0) } ?? true }, asking: asking),
        everyChat: sideChats(every, asking: asking),
        hasEveryChat: hasEveryChat(sources.chatsRead),
        showsChats: sources.chats.facts?.offers("sessions") == true,
        chatsRead: chatsRead(sources.chatsRead),
        showsFolders: sources.main.facts?.offers("folders") == true,
        closed: Set(fixedRows.filter { !opens(pageRoute(of: $0)) }))
}

/// What the menu says of the read of the chats. A later page that failed
/// leaves the rows already read, so only the first page counts.
private func chatsRead(_ state: ReadState<PagedList<InTheStore>>) -> ChatsRead {
    switch state {
    case .loading: .loading
    case .failed: .failed
    case .notAsked, .loaded: .held
    }
}

/// Whether the chats were read to the last page. A source that never asked
/// holds all it has.
private func hasEveryChat(_ state: ReadState<PagedList<InTheStore>>) -> Bool {
    switch state {
    case .notAsked: true
    case .loading, .failed: false
    case .loaded(let list): list.more == .end
    }
}

/// The kinds of session the owner talks in. A job's sessions are under
/// "Jobs", and a helper under the chat that started it.
private let listedKinds: Set<SessionKind> = [.chat, .coding, .review]

/// The route a fixed row of the menu opens.
private func pageRoute(of row: SideRow) -> Route {
    switch row {
    case .brand: .status
    case .newChat: .home
    case .search: .search
    case .settings: .settings(.general)
    case .needsYou(let place): place.page
    case .place(.jobs): .jobs
    case .place(.artifacts): .artifacts
    case .place(.memory): .memory
    case .place(.skills): .skills
    case .place(.connections): .connections
    case .folder(let folder): .folder(folder)
    case .chat(let session): .chat(session)
    }
}

func inMenuOrder(_ left: Folder, _ right: Folder) -> Bool {
    (left.name, left.id.rawValue) < (right.name, right.id.rawValue)
}

/// The most recent first.
private func inListOrder(_ sessions: [Session]) -> [Session] {
    sessions.sorted { ($0.lastAt, $0.id.rawValue) > ($1.lastAt, $1.id.rawValue) }
}

private func sideChats(
    _ sessions: [Session], asking: Set<NeedsYouPlace>
) -> [SideChat] {
    sessions.map { session in
        SideChat(
            id: session.id, name: chatName(session), asking: asking.contains(.chat(session.id)))
    }
}

/// A chat's name as the app shows it: the owner's name for it, else its
/// job's name, else the start of its first message up to a whole word, else
/// none.
public func chatName(_ session: Session) -> SideChatName {
    if let name = session.name { return .named(RecordText(name)) }
    // A job's first message is its instructions, the same each time it runs.
    if let job = session.job { return .named(jobsName(job.job)) }
    if let words = session.firstWords { return .firstWords(endedAtAWord(asChatText(words))) }
    return .unnamed
}

/// The start of a longer text without the word it was cut in, and "…" after
/// it. A text that is not cut, or that is one long word, keeps all of it.
private func endedAtAWord(_ text: MarkedText) -> MarkedText {
    guard text.cut else { return text }
    let words = text.text.lastIndex(of: " ").map { text.text[..<$0] } ?? text.text[...]
    let length = words.unicodeScalars.count
    return MarkedText(
        text: words + "…", source: text.source, unseen: text.unseen.filter { $0.end <= length },
        cut: true, whole: text.whole)
}

/// The first words of a text, no more than `most` characters, ended at a
/// whole word. A shorter text is given as it is.
func firstWords(of text: MarkedText, within most: Int) -> MarkedText {
    let characters = text.text.unicodeScalars
    guard characters.count > most else { return endedAtAWord(text) }
    // One more than it may hold: a space there ends a word that just fits.
    let start = String(String.UnicodeScalarView(characters.prefix(most + 1)))
    return endedAtAWord(
        MarkedText(
            text: start, source: text.source, unseen: text.unseen, cut: true, whole: text.whole))
}

/// The folder shown open: the one whose page is shown, or the one that holds
/// the chat shown.
private func openFolder(_ route: Route, sessions: [SessionId: Session]) -> FolderId? {
    if case .folder(let folder) = route { return folder }
    return route.session.flatMap { sessions[$0]?.folder }
}

/// The row of the open page among what needs the owner, if it is there.
private func rowAmongNeeds(_ route: Route, _ waiting: Set<NeedsYouPlace>) -> SideRow? {
    let place: NeedsYouPlace? =
        switch route {
        case .job(let job, _): .job(job)
        case .connector(let server): .account(server)
        default: route.session.map { .chat($0) }
        }
    return place.flatMap { waiting.contains($0) ? .needsYou($0) : nil }
}

/// The row of the side menu that leads to the route's page.
private func sideRow(of route: Route) -> SideRow? {
    if let session = route.session { return .chat(session) }
    switch route {
    case .home: return .newChat
    case .search: return .search
    case .folder(let folder): return .folder(folder)
    case .status, .notices, .keepHere, .leaveSafeMode: return .brand
    // The rest of these open from the developer settings.
    case .settings, .questionHistory, .audit, .memoryTest, .recordSent, .recordCompare, .rerun,
        .words, .killTests, .parts, .machinery, .safetyRecord, .improvement, .configs,
        .experiments:
        return .settings
    default: return sidePlace(of: route.name).map(SideRow.place)
    }
}

/// The place a route's page belongs to.
private func sidePlace(of route: RouteName) -> SidePlace? {
    switch route {
    case .jobs, .job, .jobHow, .jobEdit, .jobCheck, .jobRehearse, .jobForm: .jobs
    // One beside its chat belongs to that chat's row.
    case .artifacts, .artifactAlone: .artifacts
    case .memory, .memoryFact: .memory
    case .skills, .skill, .addSkill, .newSkill, .candidate: .skills
    case .connections, .connector, .addAccount, .sentAndChanged, .sentOne: .connections
    default: nil
    }
}
