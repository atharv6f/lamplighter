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

@MainActor @Test func connectionsPutsTheHeldBackConnectorFirstAndCountsWhatIsWithinReach() throws {
    let frame = try frame("Connections")
    let loader = frame.source.loader
    let state = connectionsState(
        ConnectionsReads(
            connectors: loader.state(Calls.connectorList, ConnectorListParams()),
            sites: loader.state(Calls.siteList, SiteListParams()),
            repos: loader.state(Calls.repoList, RepoListParams()),
            copies: loader.state(Calls.copyList, CopyListParams())),
        zone: frame.zone)
    guard case .rows(let rows) = state.connectors else {
        Issue.record("the connectors are not read")
        return
    }
    #expect(rows.map(\.server) == ["Notion", "Gmail", "Calendar", "Slack", "GitHub"])
    #expect(rows.map(\.control) == [.review, .open, .open, .open, .connect])
    #expect(
        state.reach.map(\.line) == [
            "2 sites the browser may read. On 1 of them it reads as you.",
            "2 repositories Lamplighter may code in and review",
            "3 copies of your repositories, where coding happens",
        ])
}

@MainActor @Test func aServiceWithNoConnectorShowsAnEmptyListAndNothingWithinReach() throws {
    let frame = try frame("Connections.none")
    let loader = frame.source.loader
    let state = connectionsState(
        ConnectionsReads(
            connectors: loader.state(Calls.connectorList, ConnectorListParams()),
            sites: loader.state(Calls.siteList, SiteListParams()),
            repos: loader.state(Calls.repoList, RepoListParams()),
            copies: loader.state(Calls.copyList, CopyListParams())),
        zone: frame.zone)
    guard case .rows(let rows) = state.connectors else {
        Issue.record("the connectors are not read")
        return
    }
    #expect(rows.isEmpty)
    #expect(
        state.reach.map(\.line) == [
            "0 sites the browser may read.",
            "0 repositories Lamplighter may code in and review",
            "0 copies of your repositories, where coding happens",
        ])
}

@MainActor @Test func theConnectorPagesShowGmailsToolsAndNotionsReview() throws {
    let gmail = try frame("Connector")
    #expect(gmail.navigation.current == .connector(server: "Gmail"))
    guard
        case .tools(let tools) = connectorPageState(
            gmail.source.loader.state(Calls.connectorGet, ConnectorGetParams(server: "Gmail")),
            zone: gmail.zone)
    else {
        Issue.record("Gmail's tools are not read")
        return
    }
    #expect(tools.tools.map(\.on) == [true, true, true, nil])
    #expect(tools.signIn.detail == "Kept in your Keychain. It ends on 14 December.")
    let notion = try frame("ConnectorReview")
    guard
        case .review(let review) = connectorPageState(
            notion.source.loader.state(Calls.connectorGet, ConnectorGetParams(server: "Notion")),
            zone: notion.zone)
    else {
        Issue.record("Notion's review is not read")
        return
    }
    #expect(review.changed.map(\.label) == ["New:", "Changed:"])
    #expect(review.unchanged.count == 2)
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
