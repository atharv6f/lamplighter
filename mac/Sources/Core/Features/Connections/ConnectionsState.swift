// The connections page: the owner's accounts, the ones waiting for the owner
// first and each with a line only when it can't be used, then the accounts
// that can be added, and the rows for web sites, repositories and working
// copies, each drawn only when the service offers it. Built from `connector.list`, `site.list`, `repo.list` and
// `copy.list`.

import Foundation
import LinkRecords
import Words

/// What the connections page shows.
public struct ConnectionsState: Sendable, Equatable {
    /// The accounts, or why they are not shown.
    public let accounts: AccountsList
    /// The rows for web sites, repositories and working copies, in the canvas's order. Each is
    /// there only when the service offers what it opens.
    public let reach: [ReachRow]
}

/// The accounts, as the page shows them.
public enum AccountsList: Sendable, Equatable {
    /// The list has not come.
    case loading
    /// It could not be read.
    case failed(ReadFailure)
    /// The owner's accounts, the ones waiting for them first, and the ones
    /// they can add.
    case accounts(yours: [AccountRow], add: [AccountRow])
}

/// One account's row. Pressing it opens the account's page.
public struct AccountRow: Sendable, Equatable, Identifiable {
    /// The account.
    public let head: AccountHead
    /// Why it can't be used, when its button does not say it.
    public let line: AppWords?
    /// What is at its right.
    public let control: AccountControl

    /// The server names the row.
    public var id: String { head.server }
    /// Whether the row waits for the owner, which draws a dot beside it.
    public var waits: Bool {
        switch control {
        case .review, .finish, .signIn: true
        case .connect, .open: false
        }
    }
}

/// What is at the right of an account's row.
public enum AccountControl: Sendable, Equatable {
    /// "Review": its tools changed.
    case review
    /// "Finish setup": it is signed in, and nothing is allowed yet.
    case finish
    /// "Sign in": it was connected, and its sign-in ended.
    case signIn
    /// "Connect": it is not connected.
    case connect
    /// Nothing but the way in.
    case open

    /// The words of its button, for one that has a button.
    public var button: AppWords? {
        switch self {
        case .review: "Review"
        case .finish: "Finish setup"
        case .signIn: "Sign in"
        case .connect: "Connect"
        case .open: nil
        }
    }
}

/// A row for web sites, repositories and working copies.
public struct ReachRow: Sendable, Equatable, Identifiable {
    /// The route it opens.
    public let route: Route
    /// Its title.
    public let title: AppWords
    /// How many there are, or that they could not be read. Nil until the
    /// read comes.
    public let count: AppWords?

    /// The route names the row.
    public var id: RouteName { route.name }
}

/// The reads the connections page draws from. A read the service does not
/// offer is nil.
public struct ConnectionsReads: Sendable {
    /// `connector.list`.
    public let connectors: ReadState<ConnectorListReturns>
    /// `site.list`, when the service offers sites.
    public let sites: ReadState<SiteListReturns>?
    /// `repo.list`, when it offers coding.
    public let repos: ReadState<RepoListReturns>?
    /// `copy.list`, when it offers coding.
    public let copies: ReadState<CopyListReturns>?

    /// Gathers the reads.
    public init(
        connectors: ReadState<ConnectorListReturns>, sites: ReadState<SiteListReturns>?,
        repos: ReadState<RepoListReturns>?, copies: ReadState<CopyListReturns>?
    ) {
        self.connectors = connectors
        self.sites = sites
        self.repos = repos
        self.copies = copies
    }
}

/// Builds the connections page.
public func connectionsState(_ reads: ConnectionsReads, zone: DrawingZone) -> ConnectionsState {
    var reach: [ReachRow] = []
    if let sites = reads.sites {
        reach.append(
            ReachRow(route: .sites, title: "Web sites", count: count(of: sites, \.sites.count)))
    }
    if let repos = reads.repos {
        reach.append(
            ReachRow(route: .repos, title: "Repositories", count: count(of: repos, \.repos.count)))
    }
    if let copies = reads.copies {
        reach.append(
            ReachRow(
                route: .copies, title: "Working copies", count: count(of: copies, \.copies.count)))
    }
    return ConnectionsState(accounts: accountsList(reads.connectors, zone: zone), reach: reach)
}

private func accountsList(_ read: ReadState<ConnectorListReturns>, zone: DrawingZone)
    -> AccountsList
{
    switch read {
    case .notAsked, .loading: return .loading
    case .failed(let failure): return .failed(failure)
    case .loaded(let answer):
        let offered = answer.offered ?? []
        // One that was added and never signed in to is still one to add, so
        // stopping halfway leaves no row to clean up.
        let begun = answer.connectors.filter { connector in
            isUnused(connector) && offered.contains { $0.server == connector.server }
        }
        let notYours = Set(begun.map(\.server))
        let yours = answer.connectors.filter { !notYours.contains($0.server) }.map { connector in
            accountRow(
                connector, offered.first { $0.server == connector.server }, zone: zone)
        }
        let connected = Set(yours.map(\.id))
        let add = offered.filter { !connected.contains($0.server) }.map { offer in
            AccountRow(
                head: AccountHead(offer.server, offer), line: nil,
                control: .connect)
        }
        // The service's order is kept within each.
        return .accounts(yours: yours.filter(\.waits) + yours.filter { !$0.waits }, add: add)
    }
}

private func isUnused(_ connector: Connector) -> Bool {
    connector.state == .signInNeeded && connector.approvedAt == nil
}

/// One connected account's row, from its state.
private func accountRow(_ connector: Connector, _ offered: OfferedConnector?, zone: DrawingZone)
    -> AccountRow
{
    let line: AppWords?
    let control: AccountControl
    switch connector.state {
    case .heldBack: (line, control) = ("Its tools have changed", .review)
    case .notApproved: (line, control) = (nil, .finish)
    case .signInNeeded: (line, control) = (expired(connector, zone: zone), .signIn)
    case .down: (line, control) = (AccountWords.notAnswering, .open)
    case .ready: (line, control) = (nil, .open)
    // A state this app does not know is not taken for ready.
    default: (line, control) = (AccountWords.unknownState, .open)
    }
    return AccountRow(
        head: AccountHead(connector.server, offered), line: line, control: control)
}

private func expired(_ connector: Connector, zone: DrawingZone) -> AppWords? {
    connector.signInEnds.map { "Sign-in expired on \(MemoryDays.day($0.date, in: zone))" }
}

private func count<Answer>(of read: ReadState<Answer>, _ count: (Answer) -> Int) -> AppWords? {
    switch read {
    case .notAsked, .loading: nil
    case .failed: ReadWords.couldNotRead
    case .loaded(let answer): AppWords("\(count(answer))")
    }
}

/// The names a sign-in may pass to its command: the ones `connector.list`
/// gave, connected or on offer.
public func listedServers(_ read: ReadState<ConnectorListReturns>) -> [String] {
    guard case .loaded(let answer) = read else { return [] }
    return answer.connectors.map(\.server) + (answer.offered ?? []).map(\.server)
}
