// The connections page, the page that adds an account and an account's page: a
// row for each app with its accounts, the apps with none, the rows for web sites only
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

private func apps(_ list: AccountsList) -> [AppRow] {
    guard case .apps(let rows, _) = list else { return [] }
    return rows
}

private func notConnected(_ list: AccountsList) -> [String] {
    guard case .apps(_, let none) = list else { return [] }
    return none.map(\.service)
}

@Test func anAppsAccountsShareItsRowAndEachSaysWhyItCannotBeUsed() {
    let page = connections(
        [
            madeUpConnector("notion", .heldBack), madeUpConnector("gmail"),
            madeUpConnector("gmail2", .signInNeeded, of: "gmail", ends: memoryDaysAgo(1)),
            madeUpConnector("slack", .down),
            madeUpConnector("files", .notApproved, approved: nil),
        ],
        offered: [
            madeUpOffer("gmail"), madeUpOffer("github"), madeUpOffer("notion"),
            madeUpOffer("slack"),
        ])
    let rows = apps(page.accounts)
    #expect(rows.map(\.id) == ["gmail", "notion", "slack", "files"])
    #expect(
        rows.map { $0.accounts.map(\.id) } == [
            ["gmail", "gmail2"], ["notion"], ["slack"], ["files"],
        ])
    #expect(
        rows.flatMap(\.accounts).map(\.trouble) == [
            nil, "Sign-in expired on December 11", "Its tools have changed",
            "It isn't responding", "Setup isn't finished",
        ])
    // A server of the owner's own is one account, made from its file.
    #expect(rows.map(\.canAdd) == [true, true, true, false])
    #expect(notConnected(page.accounts) == ["github"])
}

@Test func anAccountWhoseSignInEndedOnAnUnknownDayStillSaysSo() {
    let page = connections([
        madeUpConnector("github", .signInNeeded),
        // One never approved was never in use, so nothing ended.
        madeUpConnector("drive", .signInNeeded, approved: nil),
    ])
    #expect(
        apps(page.accounts).flatMap(\.accounts).map(\.trouble) == ["Signed out", "Not signed in"])
}

@Test func anAccountAddedAndNeverSignedInToIsNoneYet() {
    let offered = [madeUpOffer("gmail"), madeUpOffer("notion"), madeUpOffer("slack")]
    let page = connections(
        [
            madeUpConnector("gmail"),
            // Added, and left before the sign-in: "Add" takes it up again.
            madeUpConnector("notion", .signInNeeded, approved: nil, signedIn: nil),
            // One of the owner's own is always theirs.
            madeUpConnector("drive", .signInNeeded, approved: nil, signedIn: nil),
        ], offered: offered)
    #expect(apps(page.accounts).map(\.id) == ["gmail", "drive"])
    #expect(notConnected(page.accounts) == ["notion", "slack"])
}

@Test func aStateThisAppDoesNotKnowIsNotTakenForWorking() {
    let page = connections([madeUpConnector("Odd", ConnectorState(rawValue: "paused"))])
    #expect(apps(page.accounts).first?.accounts.first?.trouble == AccountWords.unknownState)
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

/// The ways to sign in to a new account of an app.
private func ways(_ offer: OfferedConnector, among accounts: [Connector] = []) -> [NewAccountWay] {
    let state = addAccountState(
        offer.service, listed: accountList(accounts, offered: [offer]))
    guard case .signIn(_, let ways) = state else { return [] }
    return ways
}

@Test func aSignInPutsAControlOnEachPart() throws {
    let offer = madeUpOffer("gmail", needs: .clientIdAndSecret, steps: threeSteps)
    let way = try #require(ways(offer).first)
    #expect(way.keyOf == nil && way.page.ended == nil)
    #expect(
        way.page.parts.map(\.control) == [
            .open(page: "https://example.org/new", words: "Open Google"), .type(.clientIdAndSecret),
            .signIn("Sign in with Google"),
        ])
    #expect(way.page.parts.map(\.number) == [1, 2, 3])
    #expect(way.page.first?.text.hasPrefix("The first time, Google") == true)
}

@Test func whereAKeyIsKeptTheOwnerSaysWhoseAccountItIs() {
    let offer = madeUpOffer(
        "calendar", keysOf: ["gmail"], needs: .clientIdAndSecret, steps: threeSteps)
    let found = ways(offer, among: [madeUpConnector("gmail")])
    #expect(found.map(\.keyOf) == ["gmail", nil])
    #expect(found.map(\.person) == [RecordText("jo@larkspur.example"), nil])
    // The person whose key it is types nothing. Anybody else makes one.
    #expect(found.map(\.page.typed) == [.nothing, .clientIdAndSecret])
    #expect(found.map(\.page.parts.count) == [1, 3])
    #expect(found[0].page.first == nil)
}

@Test func aWaitForGoogleSaysWhatToDoWhenGoogleShowsAnErrorThere() {
    // Google refuses anyone but the key's own account on its own page, and the
    // app hears nothing of it.
    let google = madeUpOffer(
        "calendar", keysOf: ["gmail"], needs: .clientIdAndSecret, steps: threeSteps)
    let found = ways(google, among: [madeUpConnector("gmail")])
    #expect(
        found.map(\.page.blocked) == [
            AccountWords.pickAnotherAccount, AccountWords.useTheKeysAccount,
        ])
    #expect(ways(madeUpOffer("notion")).map(\.page.blocked) == [nil])
    // Signing in once more on the account's own page, also while it works.
    guard case .connected(let calendar) = page(madeUpConnector("calendar"), offered: [google])
    else {
        Issue.record("A connected account shows its page")
        return
    }
    #expect(calendar.signInPage.blocked == AccountWords.useTheKeysAccount)
}

@Test func anAppIsPickedFirstAndOneNotOfferedSaysSo() {
    let listed = accountList([], offered: [madeUpOffer("gmail"), madeUpOffer("slack")])
    guard case .pick(let apps) = addAccountState(nil, listed: listed) else {
        Issue.record("Every app is there to pick")
        return
    }
    #expect(apps.map(\.service) == ["gmail", "slack"])
    #expect(addAccountState("files", listed: listed) == .notOffered)
    #expect(addAccountState(nil, listed: .loading) == .loading)
    #expect(addAccountState("gmail", listed: .failed(.noAnswer)) == .failed(.noAnswer))
}

@Test func anAccountWhoseSignInEndedSaysSoAndKeepsWhatWasAllowed() {
    let offer = madeUpOffer("github", needs: .token, steps: threeSteps)
    let ended = madeUpConnector("github", .signInNeeded, ends: memoryDaysAgo(2))
    guard case .signIn(let head, let page) = page(ended, offered: [offer]) else {
        Issue.record("An account whose sign-in ended shows how to sign in")
        return
    }
    #expect(head.server == "github")
    #expect(page.ended == "Your sign-in expired on December 10")
    #expect(page.parts.last?.control == .signIn("Connect"))
    #expect(page.foot == AccountWords.keptInKeychain)
}

@Test func aSignInThatEndedNeedsNoNewKey() {
    let offer = madeUpOffer("gmail", needs: .clientIdAndSecret, steps: threeSteps)
    guard
        case .signIn(_, let ended) = page(
            madeUpConnector("gmail", .signInNeeded), offered: [offer]),
        case .signIn(_, let never) = page(
            madeUpConnector("gmail", .signInNeeded, approved: nil, signedIn: nil),
            offered: [offer])
    else {
        Issue.record("An account to sign in to shows how")
        return
    }
    #expect(ended.typed == .nothing && ended.parts.count == 1)
    #expect(never.typed == .clientIdAndSecret, "no key was ever kept with it")
}

@Test func aConnectorOfTheOwnersOwnHasTheSignInAlone() {
    let own = madeUpConnector("shelf", .signInNeeded, approved: nil, signedIn: nil)
    guard case .signIn(_, let page) = page(own) else {
        Issue.record("A connector to sign in to shows how")
        return
    }
    #expect(page.parts.map(\.control) == [.signIn("Sign in")])
    #expect(page.foot == nil, "no secret is typed")
    #expect(page.app.title == RecordText("Made-up shelf") && page.app.icon == .other)
}

@Test func aConnectedAccountSaysItsSignInAndCanTakeANewToken() {
    let ready = madeUpConnector("github", ends: memoryDaysAgo(-2))
    let offer = madeUpOffer("github", needs: .token, steps: threeSteps)
    guard case .connected(let github) = page(ready, offered: [offer]),
        case .connected(let notion) = page(
            madeUpConnector("notion", .down), offered: [madeUpOffer("notion")])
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

@Test func theMainSwitchIsThereOnlyBesideAnotherAccountOfTheApp() throws {
    func main(_ accounts: [Connector], of server: String) throws -> MainAccount? {
        let shown = try #require(accounts.first { $0.server == server })
        let state = connectorPageState(
            server, listed: accountList(accounts), got: connectorRead(shown, []), zone: memoryZone)
        guard case .connected(let page) = state else {
            Issue.record("A ready account shows its page")
            return nil
        }
        return page.main
    }
    let first = madeUpConnector("gmail")
    #expect(try main([first], of: "gmail") == nil)
    #expect(try main([first, madeUpConnector("slack")], of: "gmail") == nil)
    // One not in use yet is none to choose.
    let unfinished = madeUpConnector(
        "gmail2", .notApproved, of: "gmail", main: false, approved: nil)
    #expect(try main([first, unfinished], of: "gmail") == nil)
    let second = madeUpConnector("gmail2", of: "gmail", main: false)
    let isMain = try #require(try main([first, second], of: "gmail"))
    #expect(isMain.isOn && !isMain.canTurnOn)
    let isNot = try #require(try main([first, second], of: "gmail2"))
    #expect(!isNot.isOn && isNot.canTurnOn)
    // One used only when it is named is nobody's main account.
    let named = madeUpConnector("gmail2", of: "gmail", use: .named, main: false)
    #expect(try main([first, named], of: "gmail2")?.canTurnOn == false)
}

@Test func aHeldBackConnectorIsReviewedWithExactlyWhatChangedAndTheHashShown() throws {
    let state = page(
        madeUpConnector("Notion", .heldBack, hash: "tools-2"),
        [
            madeUpTool("notion_search"), madeUpTool("notion_fetch", answer: .never),
            madeUpTool(
                "notion_share", .irreversible, change: .new,
                description: "Publishes a page to the web."),
            madeUpTool(
                "notion_create", .reversibleWrite, change: .changed,
                description: "Creates a page in any space.", approved: "Creates a private page.",
                otherChanges: "+ \"space\": \"Any space.\""),
            madeUpTool("notion_old", change: .gone, answer: .never),
        ])
    guard case .review(let review) = state else {
        Issue.record("A held back connector shows its review")
        return
    }
    #expect(review.changed.map(\.label) == ["New:", "Changed:", "Removed:"])
    #expect(
        review.changed.map(\.line.title) == [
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
        review.changed[1].line.tools[0].words
            == memoryWords("Creates a page in any space.", source: .outside))
    #expect(review.unchanged.lines.map(\.id) == ["notion_search", "notion_fetch"])
    #expect(review.shown == Hash(rawValue: "tools-2"))
    // A new tool is never used until the owner answers for it, whatever its
    // record says, and one at Never stays there.
    #expect(review.changed.map(\.line.answer) == [.never, .allow, .never])
    #expect(review.unchanged.lines.map(\.answer) == [.allow, .never])
}

@Test func aReviewSaysWhenItHoldsOnlyTheStartOfWhatChanged() throws {
    let start = MarkedText(text: "+ \"a\": 1", source: .outside, unseen: [], cut: true)
    let whole = MarkedText(text: "+ \"a\": 1", source: .outside, unseen: [], cut: false)
    let state = page(
        madeUpConnector("Notion", .heldBack),
        [start, whole].enumerated().map { place, changes in
            ConnectorTool(
                name: "tool_\(place)", serverTool: "tool", actionClass: .read,
                seenByOthers: false, canUndo: false, answer: .allow, mayAllow: true,
                change: .changed,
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

@Test func anotherPersonsKeyDoesNotKeepThisOne() {
    let two = accountList([
        madeUpConnector("gmail"),
        madeUpConnector("gmail2", of: "gmail", address: "sam@halyard.example"),
    ])
    #expect(clientRemovedWith(account: "gmail", in: two) != nil)
}

@Test func theClientStaysWhileAnotherAccountOfTheCompanyIsSignedIn() {
    let both = accountList([madeUpConnector("gmail"), madeUpConnector("calendar")])
    #expect(clientRemovedWith(account: "gmail", in: both) == nil)
    let signedOut = accountList([
        madeUpConnector("gmail"), madeUpConnector("calendar", .signInNeeded, signedIn: nil),
    ])
    #expect(clientRemovedWith(account: "gmail", in: signedOut) != nil)
}
