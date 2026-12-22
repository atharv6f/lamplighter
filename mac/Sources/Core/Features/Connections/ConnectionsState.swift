// The connections page: each connector with a line that says whether it can
// be used, a connector waiting for the owner's look first, and the rows
// under "Also within reach" for web sites, repositories and working copies,
// each drawn only when the service offers it. Built from `connector.list`,
// `site.list`, `repo.list` and `copy.list`.

import Foundation
import LinkRecords
import Words

/// What the connections page shows.
public struct ConnectionsState: Sendable, Equatable {
    /// The connectors, or why they are not shown.
    public let connectors: ConnectionsList
    /// The rows under "Also within reach", in the canvas's order. Each is
    /// there only when the service offers what it opens.
    public let reach: [ReachRow]
}

/// The connectors, as the page shows them.
public enum ConnectionsList: Sendable, Equatable {
    /// The list has not come.
    case loading
    /// It could not be read.
    case failed(ReadFailure)
    /// The connectors, the ones waiting for the owner first.
    case rows([ConnectorRow])
}

/// One connector's row.
public struct ConnectorRow: Sendable, Equatable, Identifiable {
    /// The connector's server, which opens its page.
    public let server: String
    /// Its name, as the service writes it.
    public let name: RecordText
    /// What its state means for the owner.
    public let line: AppWords
    /// The control at its right.
    public let control: ConnectorControl
    /// Whether the row waits for the owner, with the dot the side menu
    /// counts.
    public let waits: Bool

    /// The server names the row.
    public var id: String { server }
}

/// The control at the right of a connector's row.
public enum ConnectorControl: Sendable, Equatable {
    /// "Review": its tools wait for the owner's look.
    case review
    /// "Connect": it is not signed in.
    case connect
    /// The row opens the connector's page.
    case open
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
    return ConnectionsState(connectors: connectorList(reads.connectors, zone: zone), reach: reach)
}

private func connectorList(_ read: ReadState<ConnectorListReturns>, zone: DrawingZone)
    -> ConnectionsList
{
    switch read {
    case .notAsked, .loading: return .loading
    case .failed(let failure): return .failed(failure)
    case .loaded(let answer):
        let rows = answer.connectors.map { connectorRow($0, zone: zone) }
        // The ones waiting for the owner come first, as the canvas draws
        // them; the service's order is kept within each.
        return .rows(rows.filter(\.waits) + rows.filter { !$0.waits })
    }
}

/// One connector's row, from its state.
func connectorRow(_ connector: Connector, zone: DrawingZone) -> ConnectorRow {
    let name = RecordText(connector.server)
    switch connector.state {
    case .heldBack:
        return ConnectorRow(
            server: connector.server, name: name,
            line:
                "Its tools changed since you approved it. Lamplighter cannot use it until you look.",
            control: .review, waits: true)
    case .notApproved:
        return ConnectorRow(
            server: connector.server, name: name,
            line: "Its tools have not been approved. Lamplighter cannot use it until you look.",
            control: .review, waits: true)
    case .signInNeeded:
        return ConnectorRow(
            server: connector.server, name: name, line: "Not connected", control: .connect,
            waits: false)
    case .down:
        return ConnectorRow(
            server: connector.server, name: name, line: "Its server does not answer.",
            control: .open, waits: false)
    case .ready:
        return ConnectorRow(
            server: connector.server, name: name, line: readyLine(connector, zone: zone),
            control: .open, waits: false)
    default:
        // A state this app does not know is not taken for ready.
        return ConnectorRow(
            server: connector.server, name: name, line: "In a state this app does not know",
            control: .open, waits: false)
    }
}

/// A ready connector's line: how many tools it has and when they were
/// approved. The record names neither what each tool does nor how many are
/// on, so the line says only what it knows.
private func readyLine(_ connector: Connector, zone: DrawingZone) -> AppWords {
    let tools: AppWords = connector.tools == 1 ? "1 tool" : "\(connector.tools) tools"
    guard let approved = connector.approvedAt else { return tools + "." }
    return tools + ", approved on \(MemoryDays.day(approved.date, in: zone))."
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

/// The connectors folder of the service a page draws, by its settings'
/// own_dir as Lamplighter ships them: the trial copy has its own, so a
/// connector copied for it never reaches the owner's real service. The
/// service does not say which folder it reads.
public func connectorsFolder(of role: LinkRole) -> AppWords {
    role == .trial ? "~/.config/lamplighter-trial/connectors" : "~/.config/lamplighter/connectors"
}

/// The servers `connector.list` gave, the only names a connector's sign-in
/// may pass to its command.
public func listedServers(_ read: ReadState<ConnectorListReturns>) -> [String] {
    guard case .loaded(let answer) = read else { return [] }
    return answer.connectors.map(\.server)
}
