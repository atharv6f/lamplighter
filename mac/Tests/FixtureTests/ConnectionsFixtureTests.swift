// The connections area's fixtures drawn into their state, as the gallery
// draws them: each held read is one the app can read, and each page says
// what the canvas draws.

import Core
import Foundation
import LinkRecords
import TestKit
import Testing

private let screensFolder = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent()  // FixtureTests
    .deletingLastPathComponent()  // Tests
    .deletingLastPathComponent()
    .appendingPathComponent("Fixtures/screens")

@MainActor private func frame(_ screen: String) throws -> ShellFrame {
    try Fixture(contentsOf: screensFolder.appendingPathComponent(screen + ".json")).pictureFrame()
}

@MainActor private func connections(_ screen: String) throws -> ConnectionsState {
    let frame = try frame(screen)
    let loader = frame.source.loader
    return connectionsState(
        ConnectionsReads(
            connectors: loader.state(Calls.connectorList, ConnectorListParams()),
            sites: loader.state(Calls.siteList, SiteListParams()),
            repos: loader.state(Calls.repoList, RepoListParams()),
            copies: loader.state(Calls.copyList, CopyListParams())),
        zone: frame.zone)
}

@MainActor private func account(_ server: String, _ screen: String) throws -> ConnectorPageState {
    let frame = try frame(screen)
    #expect(frame.navigation.current == .connector(server: server))
    let loader = frame.source.loader
    return connectorPageState(
        server, listed: loader.state(Calls.connectorList, ConnectorListParams()),
        got: loader.state(Calls.connectorGet, ConnectorGetParams(server: server)), zone: frame.zone)
}

@MainActor @Test func connectionsPutsTheOnesWaitingFirstAndCountsWhatIsWithinReach() throws {
    let state = try connections("Connections")
    guard case .accounts(let yours, let add) = state.accounts else {
        Issue.record("the accounts are not read")
        return
    }
    #expect(yours.map(\.head.server) == ["slack", "notion", "gmail", "calendar"])
    #expect(yours.map(\.control) == [.finish, .review, .works, .works])
    #expect(add.map(\.head.title) == [RecordText("GitHub")])
    #expect(
        state.reach.map(\.line) == [
            "2 sites the browser may read. On 1 of them it reads as you.",
            "2 repositories Lamplighter may code in and review",
            "3 copies of your repositories, where coding happens",
        ])
}

@MainActor @Test func withNothingConnectedAllFiveAccountsCanBeAdded() throws {
    guard case .accounts(let yours, let add) = try connections("Connections.none").accounts else {
        Issue.record("the accounts are not read")
        return
    }
    #expect(yours.isEmpty)
    #expect(
        add.map(\.head.title)
            == [
                "Gmail", "Google Calendar", "Notion", "Slack", "GitHub",
            ].map { RecordText($0) })
    #expect(!add.map(\.head.icon).contains(.other))
}

/// How one service's own sign-in is laid out.
private struct SignInLaidOut: Sendable {
    let server: String
    let screen: String
    let controls: [SignInControl]
}

/// The pages the services open are long, so a test compares only the start.
private func shortened(_ control: SignInControl) -> SignInControl {
    guard case .open(let page, let words) = control else { return control }
    return .open(page: page.prefix { $0 != "?" }.description, words: words)
}

private let google = SignInControl.open(
    page: "https://console.cloud.google.com/auth/overview/personal", words: "Open Google")

private let signIns = [
    SignInLaidOut(
        server: "gmail", screen: "Connector.gmailSignIn",
        controls: [google, .type(.clientIdAndSecret), .signIn("Sign in with Google")]),
    SignInLaidOut(
        server: "calendar", screen: "Connector.calendarSignIn",
        controls: [google, .type(.clientIdAndSecret), .signIn("Sign in with Google")]),
    SignInLaidOut(
        server: "calendar", screen: "Connector.calendarAfterGmail",
        controls: [.signIn("Sign in with Google")]),
    SignInLaidOut(
        server: "notion", screen: "Connector.notionSignIn",
        controls: [.signIn("Sign in with Notion")]),
    SignInLaidOut(
        server: "slack", screen: "Connector.slackSignIn",
        controls: [
            .open(page: "https://api.slack.com/apps", words: "Open Slack"), .type(.clientId),
            .signIn("Sign in with Slack"),
        ]),
    SignInLaidOut(
        server: "github", screen: "Connector.githubSignIn",
        controls: [
            .open(
                page: "https://github.com/settings/personal-access-tokens/new", words: "Open GitHub"
            ), .type(.token), .signIn("Connect"),
        ]),
]

@MainActor @Test(arguments: signIns)
private func eachServiceIsSignedInToItsOwnWay(_ expected: SignInLaidOut) throws {
    guard case .signIn(let page) = try account(expected.server, expected.screen) else {
        Issue.record("\(expected.screen) does not show a sign-in")
        return
    }
    #expect(page.parts.map(\.control).map(shortened) == expected.controls)
    // The page a button opens passes the check every web address passes.
    for case .open(let address, _) in page.parts.map(\.control) {
        #expect(checkedWebAddress(address) != nil, "\(address)")
    }
}

/// What one service's page says Lamplighter may do there, and with how many
/// tools.
private struct Choices: Sendable {
    let server: String
    let lookUps: [PlainName]
    let changes: [PlainName]
    let tools: Int
}

private let choices = [
    Choices(
        server: "gmail", lookUps: [.words("Read your email")],
        changes: [.words("Write drafts"), .words("Star messages")], tools: 8),
    Choices(
        server: "calendar", lookUps: [.words("See your calendars")],
        changes: [.words("Add private events")], tools: 5),
    Choices(
        server: "notion", lookUps: [.words("Read your pages")],
        changes: [.words("Add private pages")], tools: 3),
    Choices(
        server: "slack", lookUps: [.words("Read messages")],
        changes: [.words("Save drafts"), .words("Send messages")], tools: 6),
    Choices(
        server: "github",
        lookUps: [.words("Read code and history"), .words("Read issues and pull requests")],
        changes: [
            .words("Draft reviews"), .words("Submit reviews"), .words("Push to a branch"),
            .words("Open pull requests"),
        ], tools: 16),
]

@MainActor @Test(arguments: choices)
private func eachServicesToolsAreAllDrawnInItsOwnWords(_ expected: Choices) throws {
    guard
        case .choose(let page) = try account(expected.server, "Connector.\(expected.server)Choose")
    else {
        Issue.record("\(expected.server) does not show its choices")
        return
    }
    #expect(page.tools.lookUps.map(\.title) == expected.lookUps)
    #expect(page.tools.changes.map(\.title) == expected.changes)
    #expect(page.tools.lines.flatMap(\.names).count == expected.tools)
    #expect(page.tools.lines.allSatisfy { $0.on })
    #expect(page.tools.asks == AccountWords.asksFirst)
}

@MainActor @Test func theConnectedPagesShowTheirSignInAndTheReviewWhatChanged() throws {
    guard case .connected(let gmail) = try account("gmail", "Connector"),
        case .connected(let github) = try account("github", "Connector.github"),
        case .connected(let slack) = try account("slack", "Connector.slackDown"),
        case .signIn(let ended) = try account("github", "Connector.githubEnded"),
        case .review(let review) = try account("notion", "ConnectorReview")
    else {
        Issue.record("an account does not show the page of its state")
        return
    }
    #expect(gmail.tools.lines.map(\.on) == [true, true, false])
    #expect(gmail.renew == nil && github.renew != nil)
    #expect(github.signIn.detail == "Expires on 31 January")
    #expect(slack.trouble == AccountWords.down)
    #expect(ended.ended?.title == "Your sign-in expired on 4 December")
    #expect(review.changed.map(\.label) == ["New:", "Changed:"])
    #expect(review.unchanged.lines.map(\.title) == [.words("Read your pages")])
    #expect(review.off == ["notion__share_page"])
}

@MainActor @Test func theSitesPageReadsItsList() throws {
    let sites = try frame("ConnSites")
    guard
        case .rows(let rows) = sitesState(
            sites.source.loader.state(Calls.siteList, SiteListParams()), zone: sites.zone)
    else {
        Issue.record("the sites are not read")
        return
    }
    #expect(rows.map(\.host) == ["github.com", "larkspur.example.org"])
    #expect(rows.map(\.signedIn) == [true, false])
}
