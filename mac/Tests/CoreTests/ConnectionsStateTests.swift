// The connections page and an account's page: the accounts waiting for the
// owner first, the ones to add under them, the rows under "Also within
// reach" only when offered, which page an account's state shows, how a
// sign-in is laid out, and the review of exactly what changed.

import Foundation
import LinkRecords
import Testing
import Words

@testable import Core

private func connections(
    _ connectors: [Connector], offered: [OfferedConnector]? = nil, sites: [Site]? = nil,
    repos: [Repo]? = nil, copies: [Copy]? = nil
) -> ConnectionsState {
    connectionsState(
        ConnectionsReads(
            connectors: accountList(connectors, offered: offered),
            sites: sites.map {
                .loaded(SiteListReturns(sites: $0, rev: Rev(rawValue: "s-1"), atPos: 3))
            },
            repos: repos.map {
                .loaded(RepoListReturns(repos: $0, rev: Rev(rawValue: "r-1"), atPos: 3))
            },
            copies: copies.map {
                .loaded(
                    CopyListReturns(
                        copies: $0, holdersKnown: true, rev: Rev(rawValue: "w-1"), atPos: 3))
            }),
        zone: memoryZone)
}

private func yours(_ list: AccountsList) -> [AccountRow] {
    guard case .accounts(let yours, _) = list else { return [] }
    return yours
}

private func toAdd(_ list: AccountsList) -> [AccountRow] {
    guard case .accounts(_, let add) = list else { return [] }
    return add
}

@Test func anAccountWaitingForTheOwnerComesFirstWithWhatToPress() {
    let page = connections([
        madeUpConnector("Gmail"), madeUpConnector("Notion", .heldBack),
        madeUpConnector("Slack", .down),
        madeUpConnector("GitHub", .signInNeeded, ends: memoryDaysAgo(1)),
        madeUpConnector("Drive", .notApproved, approved: nil),
    ])
    let rows = yours(page.accounts)
    #expect(rows.map(\.head.server) == ["Notion", "GitHub", "Drive", "Gmail", "Slack"])
    #expect(rows.map(\.control) == [.review, .signIn, .finish, .works, .open])
    #expect(rows.map(\.waits) == [true, true, true, false, false])
    #expect(
        rows.map(\.line) == [
            .words("Its tools have changed"), .words("Sign-in expired on 11 December"),
            .words("Choose what it can do"), .words("4 tools"), .words("Not responding"),
        ])
}

@Test func anAccountOnOfferIsAddedUntilItWasSignedInTo() {
    let offered = [
        madeUpOffer("gmail", added: true), madeUpOffer("notion", added: true), madeUpOffer("slack"),
    ]
    let page = connections(
        [
            madeUpConnector("gmail"),
            // Added, and left before the sign-in: still one to add.
            madeUpConnector("notion", .signInNeeded, approved: nil, signedIn: nil),
            // One of the owner's own is always theirs.
            madeUpConnector("drive", .signInNeeded, approved: nil, signedIn: nil),
        ], offered: offered)
    #expect(yours(page.accounts).map(\.head.server) == ["drive", "gmail"])
    #expect(yours(page.accounts).last?.line == .named(RecordText("What it is for")))
    #expect(toAdd(page.accounts).map(\.head.server) == ["notion", "slack"])
    #expect(toAdd(page.accounts).map(\.control) == [.connect, .connect])
    #expect(toAdd(page.accounts).first?.head.title == RecordText("Made-up notion"))
}

@Test func aStateThisAppDoesNotKnowIsNotTakenForWorking() {
    let page = connections([madeUpConnector("Odd", ConnectorState(rawValue: "paused"))])
    #expect(yours(page.accounts).first?.line == .words(AccountWords.unknownState))
    #expect(yours(page.accounts).first?.control == .open)
}

@Test func theRowsWithinReachAreDrawnOnlyWhenOfferedAndCountWhatIsThere() {
    #expect(connections([]).reach.isEmpty)
    let page = connections(
        [],
        sites: [
            Site(host: "github.com", signedIn: true), Site(host: "example.org", signedIn: false),
        ],
        repos: [madeUpRepo("site-tools"), madeUpRepo("notes")],
        copies: [madeUpCopy("w1"), madeUpCopy("w2"), madeUpCopy("w3")])
    #expect(page.reach.map(\.route) == [.sites, .repos, .copies])
    #expect(
        page.reach.map(\.line) == [
            "2 sites the browser may read. On 1 of them it reads as you.",
            "2 repositories Lamplighter may code in and review",
            "3 copies of your repositories, where coding happens",
        ])
    let one = connections(
        [], sites: [Site(host: "github.com", signedIn: false)], repos: [madeUpRepo("a")],
        copies: [madeUpCopy("w1")])
    #expect(
        one.reach.map(\.line) == [
            "1 site the browser may read.",
            "1 repository Lamplighter may code in and review",
            "1 copy of your repositories, where coding happens",
        ])
    // Sites are offered apart from coding: a service with sites and no
    // coding draws the sites' row alone.
    let sitesAlone = connections([], sites: [Site(host: "github.com", signedIn: false)])
    #expect(sitesAlone.reach.map(\.route) == [.sites])
}

@Test func theAccountsAreLoadingOrFailedAsTheirReadIs() {
    let reads = { (read: ReadState<ConnectorListReturns>) in
        ConnectionsReads(connectors: read, sites: .loading, repos: nil, copies: nil)
    }
    #expect(connectionsState(reads(.loading), zone: memoryZone).accounts == .loading)
    #expect(
        connectionsState(reads(.failed(.noAnswer)), zone: memoryZone).accounts
            == .failed(.noAnswer))
    #expect(connectionsState(reads(.loading), zone: memoryZone).reach.first?.line == "Loading")
}

/// The page of a connector in the state given, with its tools.
private func page(
    _ connector: Connector, _ tools: [ConnectorTool] = [], offered: [OfferedConnector]? = nil
) -> ConnectorPageState {
    connectorPageState(
        connector.server, listed: accountList([connector], offered: offered),
        got: connectorRead(connector, tools), zone: memoryZone)
}

@Test func anAccountsPageFollowsItsState() {
    func shows(_ state: ConnectorPageState) -> String {
        "\(state)".prefix { $0 != "(" }.description
    }
    #expect(shows(page(madeUpConnector("a", .ready))) == "connected")
    #expect(shows(page(madeUpConnector("a", .down))) == "connected")
    #expect(shows(page(madeUpConnector("a", .down, approved: nil))) == "choose")
    #expect(shows(page(madeUpConnector("a", .notApproved, approved: nil))) == "choose")
    #expect(shows(page(madeUpConnector("a", .heldBack))) == "review")
    #expect(shows(page(madeUpConnector("a", .signInNeeded))) == "signIn")
    let nobody = connectorPageState(
        "a", listed: accountList([]), got: .notAsked, zone: memoryZone)
    #expect(nobody == .notHere)
    let offered = connectorPageState(
        "a", listed: accountList([], offered: [madeUpOffer("a")]), got: .notAsked, zone: memoryZone)
    #expect(shows(offered) == "signIn")
}

@Test func anAccountsPageIsLoadingOrFailedAsEitherReadIs() {
    func state(_ listed: ReadState<ConnectorListReturns>, _ got: ReadState<ConnectorGetReturns>)
        -> ConnectorPageState
    { connectorPageState("a", listed: listed, got: got, zone: memoryZone) }
    let ready = accountList([madeUpConnector("a")])
    #expect(state(.loading, .notAsked) == .loading)
    #expect(state(.failed(.noAnswer), .notAsked) == .failed(.noAnswer))
    #expect(state(ready, .loading) == .loading)
    #expect(state(ready, .failed(.noAnswer)) == .failed(.noAnswer))
    // The list is behind the connector's own read, and is on its way.
    #expect(state(ready, connectorRead(madeUpConnector("a", .signInNeeded), [])) == .loading)
}

private let threeSteps = [
    SetUpStep(title: "Make it", say: "On the page.", page: "https://example.org/new"),
    SetUpStep(title: "Paste it", say: "Both values."),
    SetUpStep(title: "Sign in", say: "Allow it."),
]

@Test func aSignInPutsAControlOnEachPart() throws {
    let offer = madeUpOffer("gmail", needs: .clientIdAndSecret, steps: threeSteps)
    guard
        case .signIn(let first) = connectorPageState(
            "gmail", listed: accountList([], offered: [offer]), got: .notAsked, zone: memoryZone)
    else {
        Issue.record("An account on offer shows how to sign in")
        return
    }
    #expect(!first.added && first.ended == nil)
    #expect(
        first.parts.map(\.control) == [
            .open(page: "https://example.org/new", words: "Open Google"), .type(.clientIdAndSecret),
            .signIn("Sign in with Google"),
        ])
    #expect(first.parts.map(\.number) == [1, 2, 3])
}

@Test func anAccountWhoseSignInEndedSaysSoAndKeepsWhatWasAllowed() {
    let offer = madeUpOffer("github", added: true, needs: .token, steps: threeSteps)
    let ended = madeUpConnector("github", .signInNeeded, ends: memoryDaysAgo(2))
    guard case .signIn(let page) = page(ended, offered: [offer]) else {
        Issue.record("An account whose sign-in ended shows how to sign in")
        return
    }
    #expect(page.added)
    #expect(page.ended?.title == "Your sign-in expired on 10 December")
    #expect(page.parts.last?.control == .signIn("Connect"))
    #expect(page.foot == AccountWords.tokenKeptInKeychain)
}

@Test func aConnectorOfTheOwnersOwnHasTheSignInAlone() {
    let own = madeUpConnector("drive", .signInNeeded, approved: nil, signedIn: nil)
    guard case .signIn(let page) = page(own) else {
        Issue.record("A connector to sign in to shows how")
        return
    }
    #expect(page.parts.map(\.control) == [.signIn("Sign in")])
    #expect(page.head.title == RecordText("drive") && page.head.icon == .other)
}

@Test func aConnectedAccountSaysItsSignInAndCanTakeANewToken() {
    let ready = madeUpConnector("github", ends: memoryDaysAgo(-2))
    let offer = madeUpOffer("github", added: true, needs: .token, steps: threeSteps)
    guard case .connected(let github) = page(ready, offered: [offer]),
        case .connected(let notion) = page(
            madeUpConnector("notion", .down), offered: [madeUpOffer("notion", added: true)])
    else {
        Issue.record("A connected account shows its page")
        return
    }
    #expect(
        github.signIn
            == ConnectorSignInRow(
                title: "Signed in on 2 November", detail: "Expires on 14 December"))
    #expect(github.renew?.typed == .token && github.renew?.ended == nil)
    #expect(github.trouble == nil && github.example != nil)
    #expect(notion.renew == nil)
    #expect(notion.signIn.detail == "Saved in your Mac's Keychain")
    #expect(notion.trouble == AccountWords.down && notion.example == nil)
}

@Test func aHeldBackConnectorIsReviewedWithExactlyWhatChangedAndTheHashShown() throws {
    let state = page(
        madeUpConnector("Notion", .heldBack, hash: "tools-2"),
        [
            madeUpTool("notion_search"), madeUpTool("notion_fetch", on: false),
            madeUpTool(
                "notion_share", .irreversible, change: .new,
                description: "Publishes a page to the web."),
            madeUpTool(
                "notion_create", .reversibleWrite, change: .changed,
                description: "Creates a page in any space.", approved: "Creates a private page."),
            madeUpTool("notion_old", change: .gone, on: false),
        ])
    guard case .review(let review) = state else {
        Issue.record("A held back connector shows its review")
        return
    }
    #expect(
        review.lead
            == "Its tools have changed since you allowed it on 12 November. It can't be used until you've reviewed them."
    )
    #expect(review.changed.map(\.label) == ["New:", "Changed:", "Removed:"])
    #expect(
        review.changed.map(\.tool.shown) == [
            .named(RecordText("Notion share")), .named(RecordText("Notion create")),
            .named(RecordText("Notion old")),
        ])
    #expect(
        review.changed.map(\.approved) == [
            nil, memoryWords("Creates a private page.", source: .outside), nil,
        ])
    #expect(
        review.changed[1].tool.words
            == memoryWords("Creates a page in any space.", source: .outside))
    #expect(review.unchanged.lines.map(\.id) == ["notion_search", "notion_fetch"])
    #expect(review.shown == Hash(rawValue: "tools-2"))
    // A new tool stays off until the owner turns it on, whatever its record
    // says, and one that was off stays off.
    #expect(review.off == ["notion_share", "notion_fetch"])
}
