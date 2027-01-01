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
            sites: loader.state(Calls.siteList, SiteListParams())),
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

@MainActor @Test func eachAppsAccountsStandInItsRowThenTheWebsites() throws {
    let state = try connections("Connections")
    guard case .apps(let rows, let notConnected) = state.accounts else {
        Issue.record("the accounts are not read")
        return
    }
    #expect(
        rows.map { $0.accounts.map(\.id) } == [
            ["gmail", "gmail2"], ["calendar", "calendar2"], ["notion"], ["slack"],
        ])
    #expect(rows[0].accounts.map(\.head.name) == [RecordText("Personal"), RecordText("Work")])
    #expect(rows[0].accounts.map(\.head.stamp.symbol) == [nil, .briefcase])
    #expect(
        rows.flatMap(\.accounts).compactMap(\.trouble) == [
            "Its tools have changed", "Setup isn't finished",
        ])
    #expect(notConnected.map(\.title) == [RecordText("Google Drive"), RecordText("GitHub")])
    guard case .rows(let sites) = state.sites else {
        Issue.record("the web sites are not read")
        return
    }
    #expect(sites.map(\.host) == ["library.example.org", "larkspur.example.org"])
    #expect(sites.map(\.signedIn) == [true, false])
}

@MainActor @Test(arguments: ["Connections.none", "AddAccount"])
func withNothingConnectedEveryAppCanBeAdded(_ screen: String) throws {
    let frame = try frame(screen)
    let listed = frame.source.loader.state(Calls.connectorList, ConnectorListParams())
    guard case .pick(let apps) = addAccountState(nil, listed: listed) else {
        Issue.record("the apps are not read")
        return
    }
    #expect(
        apps.map(\.title)
            == [
                "Gmail", "Google Calendar", "Google Drive", "Notion", "Slack", "GitHub",
            ].map { RecordText($0) })
    #expect(!apps.map(\.icon).contains(.other))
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
        server: "gmail", screen: "AddAccount.gmail",
        controls: [google, .type(.clientIdAndSecret), .signIn("Sign in with Google")]),
    SignInLaidOut(
        server: "calendar", screen: "AddAccount.calendar",
        controls: [google, .type(.clientIdAndSecret), .signIn("Sign in with Google")]),
    SignInLaidOut(
        server: "calendar", screen: "AddAccount.calendarAfterGmail",
        controls: [.signIn("Sign in with Google")]),
    SignInLaidOut(
        server: "drive", screen: "AddAccount.drive",
        controls: [google, .type(.clientIdAndSecret), .signIn("Sign in with Google")]),
    SignInLaidOut(
        server: "notion", screen: "AddAccount.notion",
        controls: [.signIn("Sign in with Notion")]),
    SignInLaidOut(
        server: "slack", screen: "AddAccount.slack",
        controls: [
            .open(page: "https://api.slack.com/apps", words: "Open Slack"), .type(.clientId),
            .signIn("Sign in with Slack"),
        ]),
    SignInLaidOut(
        server: "github", screen: "AddAccount.github",
        controls: [
            .open(
                page: "https://github.com/settings/personal-access-tokens/new", words: "Open GitHub"
            ), .type(.token), .signIn("Connect"),
        ]),
]

@MainActor @Test(arguments: signIns)
private func eachServiceIsSignedInToItsOwnWay(_ expected: SignInLaidOut) throws {
    let frame = try frame(expected.screen)
    #expect(frame.navigation.current == .addAccount(service: expected.server))
    let listed = frame.source.loader.state(Calls.connectorList, ConnectorListParams())
    guard case .signIn(_, let ways) = addAccountState(expected.server, listed: listed),
        let page = ways.first?.page
    else {
        Issue.record("\(expected.screen) does not show a sign-in")
        return
    }
    // Only the account of a person whose key is kept has another way.
    #expect(ways.count == (expected.screen == "AddAccount.calendarAfterGmail" ? 2 : 1))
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
        changes: [
            .words("Write drafts"), .words("Attach sheets to drafts"), .words("Send email"),
            .words("Email a file you send from here"), .words("Star messages"),
        ], tools: 11),
    Choices(
        server: "calendar", lookUps: [.words("See your calendars")],
        changes: [.words("Add private events")], tools: 5),
    Choices(
        server: "drive", lookUps: [], changes: [.words("Put copies there")], tools: 1),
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
    #expect(page.tools.lookUps.allSatisfy { $0.answer == .allow })
    #expect(page.tools.changes.allSatisfy { $0.answer == .ask })
}

@MainActor @Test func theConnectedPagesShowTheirSignInAndTheReviewWhatChanged() throws {
    guard case .connected(let gmail) = try account("gmail", "Connector"),
        case .connected(let github) = try account("github", "Connector.github"),
        case .connected(let slack) = try account("slack", "Connector.slackDown"),
        case .signIn(_, let ended) = try account("github", "Connector.githubEnded"),
        case .review(let review) = try account("notion", "ConnectorReview")
    else {
        Issue.record("an account does not show the page of its state")
        return
    }
    #expect(gmail.tools.lines.map(\.answer) == [.allow, .ask, .ask, .ask, .ask, .never])
    #expect(gmail.renew == nil && github.renew != nil)
    #expect(github.signIn.detail == "Expires on January 31")
    #expect(slack.trouble == AccountWords.notAnswering)
    #expect(ended.ended == "Your sign-in expired on December 4")
    #expect(review.changed.map(\.label) == ["New:", "Changed:"])
    #expect(review.unchanged.lines.map(\.title) == [.words("Read your pages")])
    #expect(review.changed.map(\.line.answer) == [.never, .ask])
    #expect(gmail.main?.isOn == true && github.main == nil)
}
