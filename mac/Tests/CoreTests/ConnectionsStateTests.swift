// The connections page and an account's page: the accounts waiting for the
// owner first, the ones to add under them, the rows for web sites only
// when offered, which page an account's state shows, how a
// sign-in is laid out, and the review of exactly what changed.

import Foundation
import LinkRecords
import Testing
import Words

@testable import Core

private func connections(
    _ connectors: [Connector], offered: [OfferedConnector]? = nil, sites: [Site]? = nil
) -> ConnectionsState {
    connectionsState(
        ConnectionsReads(
            connectors: accountList(connectors, offered: offered),
            sites: sites.map {
                .loaded(SiteListReturns(sites: $0, rev: Rev(rawValue: "s-1"), atPos: 3))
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
    #expect(rows.map(\.control) == [.review, .signIn, .finish, .open, .open])
    #expect(rows.map(\.waits) == [true, true, true, false, false])
    #expect(
        rows.map(\.line) == [
            "Its tools have changed", "Sign-in expired on December 11", nil, nil,
            "It isn't responding",
        ])
}

@Test func anAccountWhoseSignInEndedOnAnUnknownDayStillSaysSo() {
    let page = connections([
        madeUpConnector("GitHub", .signInNeeded),
        // One never approved was never in use, so nothing ended.
        madeUpConnector("Drive", .signInNeeded, approved: nil),
    ])
    #expect(yours(page.accounts).map(\.line) == ["Signed out", nil])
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
    #expect(toAdd(page.accounts).map(\.head.server) == ["notion", "slack"])
    #expect(toAdd(page.accounts).map(\.control) == [.connect, .connect])
    #expect(toAdd(page.accounts).first?.head.title == RecordText("Made-up notion"))
}

@Test func aStateThisAppDoesNotKnowIsNotTakenForWorking() {
    let page = connections([madeUpConnector("Odd", ConnectorState(rawValue: "paused"))])
    #expect(yours(page.accounts).first?.line == AccountWords.unknownState)
    #expect(yours(page.accounts).first?.control == .open)
}

@Test func websitesAreListedOnlyWhenOffered() {
    #expect(connections([]).sites == nil)
    let page = connections(
        [],
        sites: [
            Site(host: "library.example.org", signedIn: true),
            Site(host: "example.org", signedIn: false),
        ])
    #expect(
        page.sites
            == .rows([
                SiteRow(host: "library.example.org", signedIn: true),
                SiteRow(host: "example.org", signedIn: false),
            ]))
}

@Test func theAccountsAreLoadingOrFailedAsTheirReadIs() {
    let reads = { (read: ReadState<ConnectorListReturns>) in
        ConnectionsReads(connectors: read, sites: .loading)
    }
    #expect(connectionsState(reads(.loading), zone: memoryZone).accounts == .loading)
    #expect(
        connectionsState(reads(.failed(.noAnswer)), zone: memoryZone).accounts
            == .failed(.noAnswer))
    #expect(connectionsState(reads(.loading), zone: memoryZone).sites == .loading)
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
    #expect(page.ended == "Your sign-in expired on December 10")
    #expect(page.parts.last?.control == .signIn("Connect"))
    #expect(page.foot == AccountWords.keptInKeychain)
}

@Test func aConnectorOfTheOwnersOwnHasTheSignInAlone() {
    let own = madeUpConnector("drive", .signInNeeded, approved: nil, signedIn: nil)
    guard case .signIn(let page) = page(own) else {
        Issue.record("A connector to sign in to shows how")
        return
    }
    #expect(page.parts.map(\.control) == [.signIn("Sign in")])
    #expect(page.foot == nil, "no secret is typed")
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
                title: "Signed in on November 2", detail: "Expires on December 14",
                canSignIn: true))
    #expect(github.renew?.typed == .token && github.renew?.ended == nil)
    #expect(github.trouble == nil && github.example != nil)
    #expect(notion.renew == nil)
    #expect(notion.signIn.detail == nil && notion.signIn.canSignIn)
    #expect(notion.trouble == AccountWords.notAnswering && notion.example == nil)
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
                description: "Creates a page in any space.", approved: "Creates a private page.",
                otherChanges: "+ \"space\": \"Any space.\""),
            madeUpTool("notion_old", change: .gone, on: false),
        ])
    guard case .review(let review) = state else {
        Issue.record("A held back connector shows its review")
        return
    }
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
        review.changed.map(\.otherChanges) == [
            nil, memoryWords("+ \"space\": \"Any space.\"", source: .outside), nil,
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

@Test func aReviewSaysWhenItHoldsOnlyTheStartOfWhatChanged() throws {
    let start = MarkedText(text: "+ \"a\": 1", source: .outside, unseen: [], cut: true)
    let whole = MarkedText(text: "+ \"a\": 1", source: .outside, unseen: [], cut: false)
    let state = page(
        madeUpConnector("Notion", .heldBack),
        [start, whole].enumerated().map { place, changes in
            ConnectorTool(
                name: "tool_\(place)", serverTool: "tool", actionClass: .read,
                seenByOthers: false, canUndo: false, on: true, change: .changed,
                description: memoryWords("Made-up words.", source: .outside),
                otherChanges: changes)
        })
    guard case .review(let review) = state else {
        Issue.record("A held back connector shows its review")
        return
    }
    #expect(review.changed.map(\.changesNote) == [ConnectionsWords.changesCut, nil])
}

@Test func aReviewSaysWhatDisconnectingLeavesBehind() throws {
    func kept(_ server: String) throws -> AppWords? {
        let connector = madeUpConnector(server, .heldBack)
        let state = connectorPageState(
            server, listed: accountList([connector]),
            got: connectorRead(connector, [madeUpTool("\(server)__old", change: .gone)]),
            zone: memoryZone)
        guard case .review(let review) = state else {
            Issue.record("A held back connector shows its review")
            return nil
        }
        return review.kept
    }
    // A token is the owner's own, made at GitHub, and stays good there.
    #expect(try kept("github") == "The token works until you delete it at GitHub.")
    #expect(try kept("notion") == nil)
}

@Test func disconnectingTheLastAccountOfACompanySaysItsClientGoesToo() {
    let alone = accountList([madeUpConnector("gmail"), madeUpConnector("notion")])
    #expect(
        clientRemovedWith(account: "gmail", in: alone)
            == "This also removes your Google client ID and secret. You'll need them to connect again."
    )
    #expect(
        clientRemovedWith(account: "slack", in: accountList([madeUpConnector("slack")]))
            == "This also removes your Slack client ID. You'll need it to connect again.")
    // Notion and GitHub have none.
    #expect(clientRemovedWith(account: "notion", in: alone) == nil)
    // Until the accounts are read, it is said.
    #expect(clientRemovedWith(account: "gmail", in: .loading) != nil)
}

@Test func theClientStaysWhileAnotherAccountOfTheCompanyIsSignedIn() {
    let both = accountList([madeUpConnector("gmail"), madeUpConnector("calendar")])
    #expect(clientRemovedWith(account: "gmail", in: both) == nil)
    let signedOut = accountList([
        madeUpConnector("gmail"), madeUpConnector("calendar", .signInNeeded, signedIn: nil),
    ])
    #expect(clientRemovedWith(account: "gmail", in: signedOut) != nil)
}
