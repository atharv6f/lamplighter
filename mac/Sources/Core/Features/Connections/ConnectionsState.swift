// The connections page: the owner's accounts, each with a line that says
// whether it can be used and the ones waiting for the owner first, then the
// accounts that can be added, and the rows under "Also within reach" for web
// sites, repositories and working copies, each drawn only when the service
// offers it. Built from `connector.list`, `site.list`, `repo.list` and
// `copy.list`.

import Foundation
import LinkRecords
import Words

/// What the connections page shows.
public struct ConnectionsState: Sendable, Equatable {
    /// The accounts, or why they are not shown.
    public let accounts: AccountsList
    /// The rows under "Also within reach", in the canvas's order. Each is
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
    /// What its state means for the owner, or what a chat can do with it.
    public let line: PlainName
    /// What is at its right.
    public let control: AccountControl

    /// The server names the row.
    public var id: String { head.server }
    /// Whether the row waits for the owner, which draws a dot beside it.
    public var waits: Bool {
        switch control {
        case .review, .finish, .signIn: true
        case .connect, .works, .open: false
        }
    }
}

/// What is at the right of an account's row.
public enum AccountControl: Sendable, Equatable {
    /// "Review": its tools changed.
    case review
    /// "Continue": it is signed in, and nothing is allowed yet.
    case finish
    /// "Sign in": it was connected, and its sign-in ended.
    case signIn
    /// "Connect": it is not connected.
    case connect
    /// "Connected".
    case works
    /// Nothing but the way in.
    case open

    /// The words of its button, for one that has a button.
    public var button: AppWords? {
        switch self {
        case .review: "Review"
        case .finish: "Continue"
        case .signIn: "Sign in"
        case .connect: "Connect"
        case .works, .open: nil
        }
    }
}

/// A row under "Also within reach".
public struct ReachRow: Sendable, Equatable, Identifiable {
    /// The route it opens.
    public let route: Route
    /// Its title.
    public let title: AppWords
    /// What is there, or how its read stands.
    public let line: AppWords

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
        reach.append(ReachRow(route: .sites, title: "Web sites", line: sitesLine(sites)))
    }
    if let repos = reads.repos {
        reach.append(ReachRow(route: .repos, title: "Repositories", line: reposLine(repos)))
    }
    if let copies = reads.copies {
        reach.append(
            ReachRow(route: .copies, title: "Working copies", line: copiesLine(copies)))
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
                head: AccountHead(offer.server, offer), line: .named(RecordText(offer.about)),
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
    let line: PlainName
    let control: AccountControl
    switch connector.state {
    case .heldBack:
        (line, control) = (.words("Its tools have changed"), .review)
    case .notApproved:
        (line, control) = (.words("Choose what it can do"), .finish)
    case .signInNeeded:
        (line, control) = (.words(signInLine(connector, zone: zone)), .signIn)
    case .down:
        (line, control) = (.words("Not responding"), .open)
    case .ready:
        (line, control) = (
            offered.map { .named(RecordText($0.about)) } ?? toolsLine(connector), .works
        )
    default:
        // A state this app does not know is not taken for ready.
        (line, control) = (.words(AccountWords.unknownState), .open)
    }
    return AccountRow(
        head: AccountHead(connector.server, offered), line: line, control: control)
}

private func signInLine(_ connector: Connector, zone: DrawingZone) -> AppWords {
    guard let ends = connector.signInEnds else { return "Signed out" }
    return "Sign-in expired on \(MemoryDays.day(ends.date, in: zone))"
}

/// A connector of the owner's own has no words here, so its row counts its
/// tools.
private func toolsLine(_ connector: Connector) -> PlainName {
    .words(AccountWords.tools(connector.tools))
}

private func sitesLine(_ read: ReadState<SiteListReturns>) -> AppWords {
    switch read {
    case .notAsked, .loading: return "Loading"
    case .failed: return ReadWords.couldNotRead
    case .loaded(let answer):
        let count = answer.sites.count
        let sites: AppWords =
            count == 1 ? "1 site the browser may read." : "\(count) sites the browser may read."
        let signedIn = answer.sites.filter(\.signedIn).count
        guard signedIn > 0 else { return sites }
        return count == 1
            ? sites + " On it, it reads as you."
            : sites + " On \(signedIn) of them it reads as you."
    }
}

private func reposLine(_ read: ReadState<RepoListReturns>) -> AppWords {
    switch read {
    case .notAsked, .loading: return "Loading"
    case .failed: return ReadWords.couldNotRead
    case .loaded(let answer):
        let count = answer.repos.count
        return count == 1
            ? "1 repository Lamplighter may code in and review"
            : "\(count) repositories Lamplighter may code in and review"
    }
}

private func copiesLine(_ read: ReadState<CopyListReturns>) -> AppWords {
    switch read {
    case .notAsked, .loading: return "Loading"
    case .failed: return ReadWords.couldNotRead
    case .loaded(let answer):
        let count = answer.copies.count
        return count == 1
            ? "1 copy of your repositories, where coding happens"
            : "\(count) copies of your repositories, where coding happens"
    }
}

/// The names a sign-in may pass to its command: the ones `connector.list`
/// gave, connected or on offer.
public func listedServers(_ read: ReadState<ConnectorListReturns>) -> [String] {
    guard case .loaded(let answer) = read else { return [] }
    return answer.connectors.map(\.server) + (answer.offered ?? []).map(\.server)
}
