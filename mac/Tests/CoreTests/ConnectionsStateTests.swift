// The connections page and a connector's page: the connectors waiting for a
// look first, each state's line, the rows under "Also within reach" only
// when offered, a connector's tools with their kinds in the app's words,
// its sign-in, and the review of exactly what changed.

import Foundation
import LinkRecords
import Testing
import Words

@testable import Core

private func connections(
    _ connectors: [Connector], sites: [Site]? = nil, repos: [Repo]? = nil, copies: [Copy]? = nil
) -> ConnectionsState {
    connectionsState(
        ConnectionsReads(
            connectors: .loaded(
                ConnectorListReturns(connectors: connectors, rev: Rev(rawValue: "c-1"), atPos: 3)),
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

private func rows(_ list: ConnectionsList) -> [ConnectorRow] {
    guard case .rows(let rows) = list else { return [] }
    return rows
}

@Test func aConnectorWaitingForALookComesFirstWithReview() {
    let page = connections([
        madeUpConnector("Gmail"), madeUpConnector("Notion", .heldBack),
        madeUpConnector("GitHub", .signInNeeded), madeUpConnector("Drive", .notApproved),
    ])
    #expect(rows(page.connectors).map(\.server) == ["Notion", "Drive", "Gmail", "GitHub"])
    #expect(rows(page.connectors).map(\.control) == [.review, .review, .open, .connect])
    #expect(rows(page.connectors).map(\.waits) == [true, true, false, false])
    #expect(
        rows(page.connectors).first?.line
            == "Its tools changed since you approved it. Lamplighter cannot use it until you look.")
    #expect(rows(page.connectors).last?.line == "Not connected")
}

@Test func aReadyConnectorSaysHowManyToolsAndWhenTheyWereApproved() {
    let page = connections([
        madeUpConnector("Gmail", tools: 3), madeUpConnector("Slack", tools: 1, approved: nil),
    ])
    #expect(
        rows(page.connectors).map(\.line) == ["3 tools, approved on 12 November.", "1 tool."])
}

@Test func aStateThisAppDoesNotKnowIsNotTakenForReady() {
    let page = connections([madeUpConnector("Odd", ConnectorState(rawValue: "paused"))])
    #expect(rows(page.connectors).first?.line == "In a state this app does not know")
    #expect(rows(page.connectors).first?.waits == false)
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

@Test func theConnectorsAreLoadingOrFailedAsTheirReadIs() {
    let reads = { (read: ReadState<ConnectorListReturns>) in
        ConnectionsReads(connectors: read, sites: .loading, repos: nil, copies: nil)
    }
    #expect(connectionsState(reads(.loading), zone: memoryZone).connectors == .loading)
    #expect(
        connectionsState(reads(.failed(.noAnswer)), zone: memoryZone).connectors
            == .failed(.noAnswer))
    #expect(connectionsState(reads(.loading), zone: memoryZone).reach.first?.line == "Loading")
}

@Test func aConnectorsToolsSayTheirKindInTheAppsWordsUnlessTheHarnessSaysMore() throws {
    let page = connectorPageState(
        connectorRead(
            madeUpConnector("Gmail"),
            [
                madeUpTool("gmail_search"),
                madeUpTool("gmail_star", .reversibleWrite),
                madeUpTool("gmail_draft", .compensable, allows: "Nobody else sees a draft."),
                madeUpTool("gmail_share", .irreversible, seenByOthers: true),
                madeUpTool("gmail_send", .externalMessage, on: false, seenByOthers: true),
                madeUpTool("gmail_label", change: .gone),
            ]),
        zone: memoryZone)
    guard case .tools(let tools) = page else {
        Issue.record("A ready connector shows its tools")
        return
    }
    #expect(
        tools.tools.map(\.detail) == [
            .words("A read"), .words("A change that can be undone"),
            .allows(memoryWords("Nobody else sees a draft.", source: .harness)),
            .words("A change that cannot be undone. Someone else can see it"),
            .words("Sends a message to someone"), .words("No longer offered"),
        ])
    #expect(tools.tools.map(\.on) == [true, true, true, true, false, nil])
    // Each tool by its plain name, never the code's.
    #expect(tools.tools.first?.shown == .named(RecordText("Gmail search")))
    #expect(tools.heading == [.words("What Lamplighter may do in "), .record(RecordText("Gmail"))])
    #expect(tools.warning == nil)
}

@Test func aConnectorsSignInSaysSinceWhenAndWhenItEnds() throws {
    let signedIn = connectorPageState(
        connectorRead(madeUpConnector("Gmail", ends: memoryDaysAgo(-2)), []), zone: memoryZone)
    guard case .tools(let page) = signedIn else {
        Issue.record("A ready connector shows its tools")
        return
    }
    #expect(
        page.signIn
            == ConnectorSignInRow(
                title: "Signed in since 2 November",
                detail: "Kept in your Keychain. It ends on 14 December.", signedIn: true))
    let out = connectorPageState(
        connectorRead(madeUpConnector("GitHub", .signInNeeded, signedIn: nil), []),
        zone: memoryZone)
    guard case .tools(let notIn) = out else {
        Issue.record("A connector to sign in to shows its tools")
        return
    }
    #expect(notIn.signIn.title == "Not signed in")
    #expect(!notIn.signIn.signedIn)
}

@Test func aHeldBackConnectorIsReviewedWithExactlyWhatChangedAndTheHashShown() throws {
    let page = connectorPageState(
        connectorRead(
            madeUpConnector("Notion", .heldBack, hash: "tools-2"),
            [
                madeUpTool("notion_search"),
                madeUpTool(
                    "notion_share", .irreversible, change: .new, on: false,
                    description: "Publishes a page to the web."),
                madeUpTool(
                    "notion_create", .reversibleWrite, change: .changed,
                    description: "Creates a page in any space.",
                    approved: "Creates a private page."),
                madeUpTool("notion_old", change: .gone),
            ]),
        zone: memoryZone)
    guard case .review(let review) = page else {
        Issue.record("A held back connector shows its review")
        return
    }
    #expect(review.title == [.words("Review "), .record(RecordText("Notion"))])
    #expect(
        review.lead == [
            .record(RecordText("Notion")),
            .words(
                " changed its tools since you approved them on 12 November. Lamplighter cannot use "
            ),
            .record(RecordText("Notion")), .words(" until you have looked."),
        ])
    #expect(review.changed.map(\.label) == ["New:", "Changed:", "Gone:"])
    #expect(review.changed.map(\.on) == [false, true, nil])
    #expect(
        review.changed.map(\.shown) == [
            .named(RecordText("Notion share")), .named(RecordText("Notion create")),
            .named(RecordText("Notion old")),
        ])
    #expect(review.unchanged.map(\.shown) == [.named(RecordText("Notion search"))])
    #expect(
        review.changed[1].wordings
            == ToolWordings(
                approved: memoryWords("Creates a private page.", source: .outside),
                now: memoryWords("Creates a page in any space.", source: .outside)))
    #expect(review.newWords.map(\.name) == ["notion_share"])
    #expect(review.unchanged.map(\.name) == ["notion_search"])
    #expect(review.shown == Hash(rawValue: "tools-2"))
}

@Test func aConnectorNeverApprovedIsReviewedToo() {
    let page = connectorPageState(
        connectorRead(madeUpConnector("Drive", .notApproved, approved: nil), []),
        zone: memoryZone)
    guard case .review(let review) = page else {
        Issue.record("A connector never approved shows its review")
        return
    }
    #expect(
        review.lead == [
            .words("Lamplighter cannot use "), .record(RecordText("Drive")),
            .words(" until you have looked at its tools and approved them."),
        ])
}

@Test func anEmptyListNamesTheConnectorsFolderOfTheServiceDrawn() {
    // The trial copy reads its own folder, so a connector copied into the
    // owner's folder would never reach it.
    #expect(connectorsFolder(of: .trial).text == "~/.config/lamplighter-trial/connectors")
    #expect(connectorsFolder(of: .service).text == "~/.config/lamplighter/connectors")
    #expect(
        ConnectionsWords.addingAConnector(connectorsFolder(of: .trial)).text.contains(
            "this Lamplighter's connectors folder, ~/.config/lamplighter-trial/connectors,"))
}
