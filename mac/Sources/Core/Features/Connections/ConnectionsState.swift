// The connections page: the owner's accounts, the ones waiting for the owner
// first and each with a line only when it can't be used, then the accounts
// that can be added, then the web sites the browser can be signed in to.
// Built from `connector.list` and `site.list`.

import Foundation
import LinkRecords
import Words

/// What the connections page shows.
public struct ConnectionsState: Sendable, Equatable {
    /// The accounts, or why they are not shown.
    public let accounts: AccountsList
    /// The web sites, when it offers them.
    public let sites: SitesState?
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

/// The reads the connections page draws from. A read the service does not
/// offer is nil.
public struct ConnectionsReads: Sendable {
    /// `connector.list`.
    public let connectors: ReadState<ConnectorListReturns>
    /// `site.list`, when the service offers sites.
    public let sites: ReadState<SiteListReturns>?

    /// Gathers the reads.
    public init(
        connectors: ReadState<ConnectorListReturns>, sites: ReadState<SiteListReturns>?
    ) {
        self.connectors = connectors
        self.sites = sites
    }
}

/// Builds the connections page.
public func connectionsState(_ reads: ConnectionsReads, zone: DrawingZone) -> ConnectionsState {
    ConnectionsState(
        accounts: accountsList(reads.connectors, zone: zone),
        sites: reads.sites.map(sitesState))
}

/// The accounts of `connector.list`, as the connections page and a job's form
/// tell them apart.
func accountsList(_ read: ReadState<ConnectorListReturns>, zone: DrawingZone) -> AccountsList {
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
    case .signInNeeded: (line, control) = (signInEnded(connector, zone: zone), .signIn)
    case .down: (line, control) = (AccountWords.notAnswering, .open)
    case .ready: (line, control) = (nil, .open)
    // A state this app does not know is not taken for ready.
    default: (line, control) = (AccountWords.unknownState, .open)
    }
    return AccountRow(
        head: AccountHead(connector.server, offered), line: line, control: control)
}

/// Why an account's row is back at "Sign in": the day it expired, or only
/// that it needs a new one when the service knows no day.
private func signInEnded(_ connector: Connector, zone: DrawingZone) -> AppWords? {
    if let ends = connector.signInEnds {
        return "Sign-in expired on \(dayAndWholeMonth(ends.date, in: zone))"
    }
    return connector.approvedAt == nil ? nil : AccountWords.signedOutRow
}

/// The names a sign-in may pass to its command: the ones `connector.list`
/// gave, connected or on offer.
public func listedServers(_ read: ReadState<ConnectorListReturns>) -> [String] {
    guard case .loaded(let answer) = read else { return [] }
    return answer.connectors.map(\.server) + (answer.offered ?? []).map(\.server)
}
