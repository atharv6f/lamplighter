// What the side menu shows: the lamp, the places with what waits in each, and
// the chats, filed in their folders or not. It is built from the stores each
// time what it read changes, and keeps nothing. While the service is not up,
// what it shows is what the main store held when the service stopped, and the
// chats come from the reader's store when the reader runs.

import LinkRecords
import Words

/// A place of the side menu, in the canvas's order.
public enum SidePlace: Sendable, Hashable, CaseIterable {
    case activity, jobs, memory, skills, connections
    /// Listed only while the app's own switch for it is on.
    case developer
}

/// The row of the side menu whose page is shown now.
public enum SideRow: Sendable, Hashable {
    /// The app's name with the lamp, which opens the status.
    case brand
    case newChat
    case search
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
    /// Whether it is asking the owner something.
    public let asking: Bool
    /// Whether it is private, which a lock shows.
    public let isPrivate: Bool
}

/// A folder of chats, with its chats listed while it is open.
public struct SideFolder: Sendable, Equatable {
    /// The folder.
    public let id: FolderId
    /// Its name.
    public let name: RecordText
    /// Whether it is open, with its chats under it.
    public let isOpen: Bool
    /// A closed folder carries the dot of a chat inside it that is asking,
    /// so filing a chat hides nothing.
    public let asking: Bool
    /// Its chats while it is open, and only those that stay listed while it
    /// is closed.
    public let chats: [SideChat]
}

/// The side menu, as one value.
public struct SideMenuState: Sendable, Equatable {
    /// The lamp beside the app's name.
    public let lamp: Lamp
    /// False while the service is not up: the counts and dots are what was
    /// saved when it stopped, drawn in grey.
    public let live: Bool
    /// The row whose page is shown, if the page has one.
    public let here: SideRow?
    /// The places listed, in order.
    public let places: [SidePlace]
    /// How many things in "Activity" need the owner: its count.
    public let needsYou: Int
    /// The places where something waits for the owner, which carry a dot.
    public let waitingAt: Set<SidePlace>
    /// The folders, by name.
    public let folders: [SideFolder]
    /// The chats in no folder, the most recent first.
    public let chats: [SideChat]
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

/// Builds the side menu from its stores, the lamp, the route shown, the
/// app's switch for the developer's place, the chats that stay listed when
/// their folder closes, and whether the gate opens a route.
@MainActor public func sideMenuState(
    from sources: SideMenuSources, lamp: Lamp, live: Bool, route: Route, showsDeveloper: Bool,
    staying: Set<SessionId> = [], opens: (Route) -> Bool
) -> SideMenuState {
    let listed = sources.chats.sessions.values.filter { listedKinds.contains($0.sessionKind) }
    let here = sideRow(of: route)
    let open = openFolder(here: here, sessions: sources.chats.sessions)
    let folders = sources.main.folders.values.sorted(by: inMenuOrder).map { folder in
        let inside = listed.filter { $0.folder == folder.id }
        return SideFolder(
            id: folder.id, name: RecordText(folder.name), isOpen: folder.id == open,
            asking: folder.id != open && inside.contains { $0.question != nil },
            chats: sideChats(inside.filter { folder.id == open || staying.contains($0.id) }))
    }
    let filed = Set(folders.map(\.id))
    let places = SidePlace.allCases.filter { $0 != .developer || showsDeveloper }
    let fixedRows = [SideRow.brand, .newChat, .search, .settings] + places.map(SideRow.place)
    return SideMenuState(
        lamp: lamp, live: live, here: here,
        places: places,
        needsYou: sources.main.attention.filter { place(of: $0.kind) == .activity }.count,
        waitingAt: Set(
            sources.main.attention.map { place(of: $0.kind) }.filter { $0 != .activity }),
        folders: folders,
        chats: sideChats(listed.filter { $0.folder.map { !filed.contains($0) } ?? true }),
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

/// The kinds of session the owner talks in. A job's sessions are under
/// "Jobs", and a helper under the chat that started it.
private let listedKinds: Set<SessionKind> = [.chat, .coding, .review]

/// The place an entry of what needs the owner is in: a fact held in
/// "Memory", a connector held back or a sign-in running out in
/// "Connections", and every other kind in "Activity". The side menu lights
/// the place's dot besides the count on "Activity", and the home page names
/// the place.
func place(of kind: AttentionKind) -> SidePlace {
    switch kind {
    case .heldFact: .memory
    case .connectorHeldBack, .signInEnding: .connections
    default: .activity
    }
}

/// The route a fixed row of the menu opens.
private func pageRoute(of row: SideRow) -> Route {
    switch row {
    case .brand: .status
    case .newChat: .home
    case .search: .search
    case .settings: .settings(.general)
    case .place(.activity): .activity
    case .place(.jobs): .jobs
    case .place(.memory): .memory
    case .place(.skills): .skills
    case .place(.connections): .connections
    case .place(.developer): .developer
    case .folder(let folder): .folder(folder)
    case .chat(let session): .chat(session)
    }
}

private func inMenuOrder(_ left: Folder, _ right: Folder) -> Bool {
    (left.name, left.id.rawValue) < (right.name, right.id.rawValue)
}

private func sideChats(_ sessions: [Session]) -> [SideChat] {
    sessions.sorted { ($0.lastAt, $0.id.rawValue) > ($1.lastAt, $1.id.rawValue) }.map { session in
        SideChat(
            id: session.id, name: chatName(session), asking: session.question != nil,
            isPrivate: session.private)
    }
}

/// A chat's name as the app shows it: the owner's name for it, else the
/// start of its first message up to a whole word, else none.
public func chatName(_ session: Session) -> SideChatName {
    if let name = session.name { return .named(RecordText(name)) }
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
private func openFolder(here: SideRow?, sessions: [SessionId: Session]) -> FolderId? {
    switch here {
    case .folder(let folder): folder
    case .chat(let session): sessions[session]?.folder
    default: nil
    }
}

/// The row of the side menu that leads to the route's page.
private func sideRow(of route: Route) -> SideRow? {
    if let session = route.session { return .chat(session) }
    switch route {
    case .home: return .newChat
    case .search: return .search
    case .folder(let folder): return .folder(folder)
    case .status, .notices, .keepHere, .leaveSafeMode: return .brand
    case .settings: return .settings
    default: return sidePlace(of: route.name).map(SideRow.place)
    }
}

/// The place a route's page belongs to.
private func sidePlace(of route: RouteName) -> SidePlace? {
    switch route {
    // The day by the hour opens from the board's Up next, so it is
    // Activity's, though it reads the jobs.
    case .activity, .activityMissed, .questionHistory, .audit, .jobsDay: .activity
    case .jobs, .job, .jobEdit, .jobCheck, .jobRehearse, .jobForm: .jobs
    case .memory, .memoryFact, .memoryTest: .memory
    case .skills, .skill, .newSkill, .candidate, .improvement, .configs, .experiments: .skills
    case .connections, .connector, .sites, .repos, .repoForm, .copies, .copyChanges: .connections
    case .developer, .recordSent, .recordCompare, .rerun, .words, .killTests, .parts, .machinery,
        .safetyRecord:
        .developer
    default: nil
    }
}
