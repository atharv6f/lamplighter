// The side menu's state: which chats it lists and in what order, the open
// folder and the dot a closed one carries, the count and dots of the places,
// the row shown, the developer's place, the chats read from the reader, and
// how the read of the chats stands.

import Foundation
import LinkRecords
import TestKit
import Testing

@testable import Core

private let london = DrawingZone(ownerZone: "Europe/London", orThisMacs: "UTC")
/// Midday on Wednesday, December 9, 2026, in London.
private let now = Date(timeIntervalSince1970: 1_796_817_600)
private let lit = Lamp(light: .lit, line: "Running", tone: .quiet)

@MainActor private func state(
    _ store: Store, chats: Store? = nil, chatsRead: ReadState<PagedList<InTheStore>> = .notAsked,
    route: Route = .home, showsDeveloper: Bool = false, staying: Set<SessionId> = [],
    opens: (Route) -> Bool = { _ in true }
) -> SideMenuState {
    sideMenuState(
        from: SideMenuSources(main: store, chats: chats ?? store, chatsRead: chatsRead),
        now: now, zone: london, lamp: lit, live: true,
        route: route, showsDeveloper: showsDeveloper, staying: staying, opens: opens)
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

@MainActor @Test func anAskingChatHasADotAndAPrivateOneALock() {
    let store = holding([
        MadeUp.session(
            "asking", with: ["last_at": at(2), "question": .string("made-up-question")]),
        MadeUp.session("private", with: ["last_at": at(1), "private": .bool(true)]),
    ])
    let chats = state(store).chats
    #expect(chats.map(\.asking) == [true, false])
    #expect(chats.map(\.isPrivate) == [false, true])
}

@MainActor @Test func aClosedFolderCarriesTheDotOfAnAskingChatInside() {
    let store = holding(
        [
            MadeUp.session(
                "filed",
                with: ["folder": .string("trips"), "question": .string("made-up-question")]),
            MadeUp.session("loose", with: [:]),
        ],
        folders: [MadeUp.folder("trips", name: "Trips")])
    let closed = state(store)
    #expect(closed.chats.map(\.id.rawValue) == ["loose"])
    #expect(closed.folders.map(\.isOpen) == [false])
    #expect(closed.folders.map(\.asking) == [true])
    #expect(closed.folders.first?.chats == [])
    // Both can be picked, though the folder is closed.
    #expect(Set(closed.everyChat.map(\.id.rawValue)) == ["filed", "loose"])
}

@MainActor @Test func theFolderOfTheChatShownIsOpenWithItsChats() {
    let store = holding(
        [MadeUp.session("filed", with: ["folder": .string("trips"), "question": .string("q")])],
        folders: [MadeUp.folder("trips", name: "Trips")])
    let open = state(store, route: .chat(SessionId(rawValue: "filed")))
    #expect(open.here == .chat(SessionId(rawValue: "filed")))
    #expect(open.folders.first?.isOpen == true)
    #expect(open.folders.first?.asking == false)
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

@MainActor @Test func onlyWhatNeedsTheOwnerTodayIsCountedOnActivity() {
    let store = Store()
    store.attention = [
        MadeUp.attention("a", kind: "question"), MadeUp.attention("b", kind: "held_fact"),
        MadeUp.attention("c", kind: "sign_in_ending"), MadeUp.attention("d", kind: "failed_run"),
    ]
    let menu = state(store)
    // The fact can wait. The sign-in names no day it ends, so it may be now.
    #expect(menu.needsYou == 3)
}

@MainActor @Test func theDevelopersPlaceIsListedOnlyWhileItsSwitchIsOn() {
    #expect(
        state(Store()).places == [.activity, .dashboard, .jobs, .memory, .skills, .connections])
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
        (.activity, .place(.activity)), (.dashboard(.memory), .place(.dashboard)),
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
    #expect(menu.needsYou == 1)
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
            .brand, .search, .settings, .place(.activity), .place(.dashboard), .place(.memory),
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
