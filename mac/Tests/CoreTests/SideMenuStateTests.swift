// The side menu's state: which chats it lists and in what order, the open
// folder, what needs the owner in place of its row among them, the row shown,
// the developer's place, the chats read from the reader, and how the read of
// the chats stands.

import Foundation
import LinkRecords
import TestKit
import Testing

@testable import Core

/// Midday on Wednesday, December 9, 2026, in London.
private let now = Date(timeIntervalSince1970: 1_796_817_600)
private let lit = Lamp(light: .lit, line: "Running")

@MainActor private func state(
    _ store: Store, chats: Store? = nil, chatsRead: ReadState<PagedList<InTheStore>> = .notAsked,
    route: Route = .home, showsDeveloper: Bool = false, staying: Set<SessionId> = [],
    keepsItsRow: SessionId? = nil, opens: (Route) -> Bool = { _ in true }
) -> SideMenuState {
    sideMenuState(
        from: SideMenuSources(main: store, chats: chats ?? store, chatsRead: chatsRead),
        now: now, lamp: lit, live: true,
        route: route, showsDeveloper: showsDeveloper, staying: staying,
        keepsItsRow: keepsItsRow, opens: opens)
}

@MainActor private func holding(_ sessions: [Session], folders: [Folder] = []) -> Store {
    let store = Store()
    store.sessions = Dictionary(uniqueKeysWithValues: sessions.map { ($0.id, $0) })
    store.folders = Dictionary(uniqueKeysWithValues: folders.map { ($0.id, $0) })
    return store
}

private func at(_ minute: Int) -> Json {
    .string("2026-12-09T14:\(minute < 10 ? "0" : "")\(minute):00Z")
}

@MainActor @Test func theOwnersChatsAreListedTheMostRecentFirst() {
    let store = holding([
        MadeUp.session("old", with: ["last_at": at(1), "name": .string("Trip")]),
        MadeUp.session("new", with: ["last_at": at(9), "session_kind": .string("coding")]),
        MadeUp.session("job", with: ["last_at": at(5), "session_kind": .string("job")]),
        MadeUp.session("helper", with: ["last_at": at(6), "session_kind": .string("helper")]),
        MadeUp.session("review", with: ["last_at": at(4), "session_kind": .string("review")]),
    ])
    #expect(state(store).chats.map(\.id.rawValue) == ["new", "review", "old"])
}

@MainActor @Test func aChatIsNamedByItsNameThenItsFirstWords() {
    let words = MarkedText(text: "Plan the made-up trip", source: .you, unseen: [], cut: false)
    let store = holding([
        MadeUp.session("named", with: ["last_at": at(3), "name": .string("Trip")]),
        MadeUp.session("started", with: ["last_at": at(2), "first_words": encoded(words)]),
        MadeUp.session("bare", with: ["last_at": at(1)]),
    ])
    #expect(
        state(store).chats.map(\.name) == [
            .named(RecordText("Trip")), .firstWords(words), .unnamed,
        ])
}

@MainActor @Test func aPrivateChatHasALock() {
    let store = holding([
        MadeUp.session("open", with: ["last_at": at(2)]),
        MadeUp.session("private", with: ["last_at": at(1), "private": .bool(true)]),
    ])
    #expect(state(store).chats.map(\.isPrivate) == [false, true])
}

/// Two chats, one in a folder, of which the one named asks something.
@MainActor private func asking(_ chat: String) -> Store {
    let store = holding(
        [
            MadeUp.session("filed", with: ["folder": .string("trips"), "last_at": at(2)]),
            MadeUp.session("loose", with: ["last_at": at(1)]),
        ],
        folders: [MadeUp.folder("trips", name: "Trips")])
    store.attention = [MadeUp.attention("asks", with: ["session": .string(chat)])]
    return store
}

@MainActor @Test func aChatThatWaitsMovesUpAndIsNotAmongTheChatsAsWell() {
    let loose = state(asking("loose"))
    #expect(loose.needsYou.map(\.place) == [.chat(SessionId(rawValue: "loose"))])
    #expect(loose.chats.isEmpty)
    // Both can be picked, though one moved up and the folder of the other is
    // closed.
    #expect(loose.everyChat.map(\.id.rawValue) == ["filed", "loose"])
    // Nor in its folder, also while that is open.
    let trips = Route.folder(FolderId(rawValue: "trips"))
    let filed = state(asking("filed"), route: trips)
    #expect(filed.needsYou.map(\.place) == [.chat(SessionId(rawValue: "filed"))])
    #expect(filed.folders.first?.isOpen == true)
    #expect(filed.folders.first?.chats == [])
}

@MainActor @Test func theOpenPageIsMarkedWhereItStands() {
    let chat = SessionId(rawValue: "loose")
    let store = asking("loose")
    #expect(state(store, route: .chat(chat)).here == .needsYou(.chat(chat)))
    store.attention = [
        MadeUp.attention("a", with: ["job": .string("morning-notes")]),
        MadeUp.attention(
            "b", with: ["kind": .string("connector_held_back"), "connector": .string("gmail")]),
    ]
    let job = JobId(rawValue: "morning-notes")
    #expect(state(store, route: .job(job)).here == .needsYou(.job(job)))
    #expect(state(store, route: .connector(server: "gmail")).here == .needsYou(.account("gmail")))
    #expect(state(store, route: .job(JobId(rawValue: "another"))).here == .place(.jobs))
}

@MainActor @Test func aChatOpenBeforeItAskedKeepsItsRowUntilItIsLeft() {
    let chat = SessionId(rawValue: "loose")
    let store = asking("loose")
    let open = state(store, route: .chat(chat), keepsItsRow: chat)
    #expect(open.needsYou.isEmpty)
    #expect(open.here == .chat(chat))
    #expect(open.chats.map(\.asking) == [true])
    // Which chat that is, is settled as it opens.
    #expect(chatThatKeepsItsRow(.chat(chat), store: store, now: now) == nil)
    store.attention = []
    #expect(chatThatKeepsItsRow(.chat(chat), store: store, now: now) == chat)
    #expect(chatThatKeepsItsRow(.home, store: store, now: now) == nil)
}

@MainActor @Test func theFolderOfTheChatShownIsOpenWithItsChats() {
    let store = holding(
        [MadeUp.session("filed", with: ["folder": .string("trips")])],
        folders: [MadeUp.folder("trips", name: "Trips")])
    let open = state(store, route: .chat(SessionId(rawValue: "filed")))
    #expect(open.here == .chat(SessionId(rawValue: "filed")))
    #expect(open.folders.first?.isOpen == true)
    #expect(open.folders.first?.chats.map(\.id.rawValue) == ["filed"])
    let page = state(store, route: .folder(FolderId(rawValue: "trips")))
    #expect(page.folders.first?.isOpen == true)
}

@MainActor @Test func aChatThatStaysListedIsTheOnlyOneInItsClosedFolder() {
    let store = holding(
        [
            MadeUp.session("stays", with: ["folder": .string("trips")]),
            MadeUp.session("goes", with: ["folder": .string("trips")]),
        ],
        folders: [MadeUp.folder("trips", name: "Trips")])
    let trips = state(store, staying: [SessionId(rawValue: "stays")]).folders.first
    #expect(trips?.isOpen == false)
    #expect(trips?.chats.map(\.id.rawValue) == ["stays"])
}

@MainActor @Test func aChatFiledInAFolderNotHeldIsListedLoose() {
    let store = holding([MadeUp.session("filed", with: ["folder": .string("gone")])])
    #expect(state(store).chats.map(\.id.rawValue) == ["filed"])
}

@MainActor @Test func theDevelopersPlaceIsListedOnlyWhileItsSwitchIsOn() {
    #expect(
        state(Store()).places == [.jobs, .memory, .skills, .connections])
    #expect(state(Store(), showsDeveloper: true).places.last == .developer)
}

@MainActor @Test func eachPageLightsItsRow() {
    let rows: [(Route, SideRow?)] = [
        (.home, .newChat), (.search, .search), (.status, .brand), (.notices, .brand),
        (
            .runDetails(SessionId(rawValue: "s1"), RunId(rawValue: "r1")),
            .chat(SessionId(rawValue: "s1"))
        ),
        (.keepHere, .brand), (.leaveSafeMode, .brand), (.settings(.privacy), .settings),
        (.settings(.secretAdd(name: "github_token")), .settings),
        (.jobForm(draft: nil), .place(.jobs)), (.jobForm(draft: "made-up-draft"), .place(.jobs)),
        (.audit, .settings), (.questionHistory, .settings),
        (.memoryTest, .settings),
        (.experiments, .place(.developer)), (.improvement, .place(.developer)),
        (.candidate(ConfigId(rawValue: "c1")), .place(.skills)),
        // What a chat changed opens from the chat, and is no place's page.
        (.copyChanges(WorkspaceId(rawValue: "w1")), nil), (.machinery, .place(.developer)),
        (.rerun(RunId(rawValue: "r1"), step: 3), .place(.developer)),
        (.recordCompare(first: nil, second: nil), .place(.developer)), (.menuBar, nil),
    ]
    for (route, row) in rows {
        #expect(state(Store(), route: route).here == row, "\(route)")
    }
}

@MainActor @Test func theChatsComeFromTheStoreGivenAndTheRestFromTheMain() {
    let main = holding([MadeUp.session("held-before", with: [:])])
    main.attention = [MadeUp.attention("a")]
    let reader = holding([MadeUp.session("saved", with: [:])])
    let menu = state(main, chats: reader)
    #expect(menu.chats.map(\.id.rawValue) == ["saved"])
    #expect(menu.needsYou.count == 1)
}

private func encoded(_ text: MarkedText) -> Json {
    .object([
        "text": .string(text.text), "source": .string(text.source.rawValue), "unseen": .array([]),
        "cut": .bool(text.cut),
    ])
}

@MainActor @Test func aRowWhoseRouteTheGateRefusesIsClosed() {
    let menu = state(Store(), showsDeveloper: true) { [.home, .jobs, .developer].contains($0) }
    #expect(
        menu.closed == [
            .brand, .search, .settings, .place(.memory),
            .place(.skills), .place(.connections),
        ])
}

@MainActor @Test func theChatsAndTheFoldersAreListedWhenTheirStoresListThem() {
    let main = Store()
    let reader = Store()
    #expect(!state(main, chats: reader).showsChats)
    #expect(!state(main, chats: reader).showsFolders)
    main.applyHello(MadeUp.hello(["folders", "sessions"]))
    #expect(!state(main, chats: reader).showsChats)
    #expect(state(main, chats: reader).showsFolders)
    reader.applyHello(MadeUp.hello(["sessions"]))
    #expect(state(main, chats: reader).showsChats)
}

@MainActor @Test func onlyTheFirstPageOfTheChatsSaysWhetherTheyLoadOrFailed() {
    let store = holding([])
    let failure = ReadFailure.refused(madeUpRefusal("not_ready", kind: .unavailable))
    let read: [(ReadState<PagedList<InTheStore>>, ChatsRead)] = [
        (.notAsked, .held),
        (.loading, .loading),
        (.failed(failure), .failed),
        (.loaded(PagedList(pages: [InTheStore()], more: .end)), .held),
        (.loaded(PagedList(pages: [InTheStore()], more: .failed(failure))), .held),
    ]
    for (given, said) in read {
        #expect(state(store, chatsRead: given).chatsRead == said)
    }
}
