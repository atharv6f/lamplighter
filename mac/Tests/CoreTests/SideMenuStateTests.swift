// The side menu's state: which chats it lists and in what order, the open
// folder, what needs the owner, the row shown in either list,
// the places, the chats read from the reader, and how the read of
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
    route: Route = .home, staying: Set<SessionId> = [],
    opens: (Route) -> Bool = { _ in true }
) -> SideMenuState {
    sideMenuState(
        from: SideMenuSources(main: store, chats: chats ?? store, chatsRead: chatsRead),
        now: now, lamp: lit, live: true,
        route: route, staying: staying, opens: opens)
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

@MainActor @Test func aChatThatWaitsKeepsItsPlaceAmongTheChatsWithADot() {
    let loose = state(asking("loose"))
    #expect(loose.needsYou.map(\.place) == [.chat(SessionId(rawValue: "loose"))])
    #expect(loose.chats.map(\.asking) == [true])
    #expect(loose.everyChat.map(\.id.rawValue) == ["filed", "loose"])
    // In its folder too, while that is open.
    let filed = state(asking("filed"), route: .folder(FolderId(rawValue: "trips")))
    #expect(filed.needsYou.map(\.place) == [.chat(SessionId(rawValue: "filed"))])
    #expect(filed.folders.first?.chats.map(\.asking) == [true])
    #expect(filed.chats.map(\.asking) == [false])
}

@MainActor @Test func aClosedFolderSaysThatAChatInItNeedsTheOwner() {
    #expect(state(asking("filed")).folders.map(\.hidesAsking) == [true])
    #expect(state(asking("loose")).folders.map(\.hidesAsking) == [false])
    // Open, the chat's own dot says so.
    let open = state(asking("filed"), route: .folder(FolderId(rawValue: "trips")))
    #expect(open.folders.map(\.hidesAsking) == [false])
}

@MainActor @Test func aClosedFolderStillKnowsItsChats() {
    let folder = state(asking("loose")).folders.first
    #expect(folder?.chats == [])
    #expect(folder?.everyChat.map(\.rawValue) == ["filed"])
}

@MainActor @Test func theOpenPageIsMarkedInTheListThatIsShown() {
    let chat = SessionId(rawValue: "loose")
    let store = asking("loose")
    let open = state(store, route: .chat(chat))
    #expect(open.here(in: .chats) == .chat(chat))
    #expect(open.here(in: .needsYou) == .needsYou(.chat(chat)))
    store.attention = [
        MadeUp.attention("a", with: ["job": .string("morning-notes")]),
        MadeUp.attention(
            "b", with: ["kind": .string("connector_held_back"), "connector": .string("gmail")]),
    ]
    let job = JobId(rawValue: "morning-notes")
    let ofJob = state(store, route: .job(job))
    #expect(ofJob.here(in: .needsYou) == .needsYou(.job(job)))
    #expect(ofJob.here(in: .chats) == .place(.jobs))
    #expect(
        state(store, route: .connector(server: "gmail")).here(in: .needsYou)
            == .needsYou(.account("gmail")))
    // A page of nothing that waits is marked in its own place.
    #expect(
        state(store, route: .job(JobId(rawValue: "another"))).here(in: .needsYou) == .place(.jobs))
}

@MainActor @Test func allTheChatsAreHeldOnlyOnceTheLastPageIsRead() {
    let failure = ReadFailure.refused(madeUpRefusal("not_ready", kind: .unavailable))
    func read(_ more: MorePages) -> ReadState<PagedList<InTheStore>> {
        .loaded(PagedList(pages: [InTheStore()], more: more))
    }
    let store = holding([])
    #expect(state(store, chatsRead: read(.end)).hasEveryChat)
    #expect(state(store).hasEveryChat)
    for partly in [
        read(.ready), read(.loading), read(.failed(failure)), .loading, .failed(failure),
    ] {
        #expect(!state(store, chatsRead: partly).hasEveryChat, "\(partly)")
    }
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

@MainActor @Test func thePlacesAreListedInTheirOrder() {
    #expect(state(Store()).places == [.jobs, .artifacts, .memory, .skills, .connections])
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
        (.experiments, .settings), (.improvement, .settings),
        (.candidate(ConfigId(rawValue: "c1")), .place(.skills)),
        // What a chat changed opens from the chat, and is no place's page.
        (.copyChanges(WorkspaceId(rawValue: "w1")), nil), (.machinery, .settings),
        (.rerun(RunId(rawValue: "r1"), step: 3), .settings),
        (.recordCompare(first: nil, second: nil), .settings), (.menuBar, nil),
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
    let menu = state(Store()) { [.home, .jobs].contains($0) }
    #expect(
        menu.closed == [
            .brand, .search, .settings, .place(.artifacts), .place(.memory),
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
