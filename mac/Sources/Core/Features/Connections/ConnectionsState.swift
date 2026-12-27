// The connections page: a row for each app the owner has an account of, with
// the accounts in it, then the apps they have none of, then the web sites the
// browser can be signed in to. Built from `connector.list` and `site.list`.

import Foundation
import LinkRecords
import Words

/// What the connections page shows.
public struct ConnectionsState: Sendable, Equatable {
    /// The apps and their accounts, or why they are not shown.
    public let accounts: AccountsList
    /// The web sites, when it offers them.
    public let sites: SitesState?
}

/// The apps and their accounts, as the page shows them.
public enum AccountsList: Sendable, Equatable {
    /// The list has not come.
    case loading
    /// It could not be read.
    case failed(ReadFailure)
    /// The apps with an account, and the ones with none.
    case apps([AppRow], notConnected: [AppHead])
}

/// One app's row, with the owner's accounts of it.
public struct AppRow: Sendable, Equatable, Identifiable {
    /// The app.
    public let app: AppHead
    /// Its accounts, in the service's order.
    public let accounts: [ListedAccount]
    /// Whether one more can be added. A server of the owner's own has only
    /// the one its file is of.
    public let canAdd: Bool

    /// The app names the row.
    public var id: String { app.service }
}

/// One of the owner's accounts in a list. Pressing it opens its page.
public struct ListedAccount: Sendable, Equatable, Identifiable {
    /// The account.
    public let head: AccountHead
    /// Why it can't be used now, or nil for one that works.
    public let trouble: AppWords?
    /// Whether it was ever in use. One whose set-up was never finished was
    /// not.
    public let wasInUse: Bool

    /// The account names the row.
    public var id: String { head.server }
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

private func accountsList(_ read: ReadState<ConnectorListReturns>, zone: DrawingZone)
    -> AccountsList
{
    switch read {
    case .notAsked, .loading: return .loading
    case .failed(let failure): return .failed(failure)
    case .loaded(let answer):
        let offered = answer.offered ?? []
        let yours = listedAccounts(answer, zone: zone)
        var apps = offered.map(AppHead.init)
        // A server of the owner's own is on offer to nobody, and comes last.
        for account in yours where !apps.contains(where: { $0.service == account.head.app.service })
        {
            apps.append(account.head.app)
        }
        let rows = apps.map { app in
            AppRow(
                app: app, accounts: yours.filter { $0.head.app.service == app.service },
                canAdd: offered.contains { $0.service == app.service })
        }
        return .apps(
            rows.filter { !$0.accounts.isEmpty },
            notConnected: rows.filter(\.accounts.isEmpty).map(\.app))
    }
}

/// The owner's accounts in `connector.list`, as every list of them tells them
/// apart. One that was added and never signed in to is none yet: "Add" takes
/// it up again, so stopping halfway leaves nothing to clean up.
func listedAccounts(_ list: ConnectorListReturns, zone: DrawingZone) -> [ListedAccount] {
    let offered = Set((list.offered ?? []).map(\.service))
    return list.connectors.filter { !(isUnused($0) && offered.contains($0.service)) }.map {
        ListedAccount(
            head: AccountHead($0), trouble: trouble($0, zone: zone),
            wasInUse: $0.approvedAt != nil)
    }
}

private func isUnused(_ connector: Connector) -> Bool {
    connector.state == .signInNeeded && connector.approvedAt == nil
}

/// Why the account can't be used, from its state.
private func trouble(_ connector: Connector, zone: DrawingZone) -> AppWords? {
    switch connector.state {
    case .ready: nil
    case .heldBack: "Its tools have changed"
    case .notApproved: "Setup isn't finished"
    case .signInNeeded: signInEnded(connector, zone: zone)
    case .down: AccountWords.notAnswering
    // A state this app does not know is not taken for ready.
    default: AccountWords.unknownState
    }
}

/// Why an account needs a sign-in: the day its last one expired, or only that
/// it needs a new one when the service knows no day.
private func signInEnded(_ connector: Connector, zone: DrawingZone) -> AppWords {
    if let ends = connector.signInEnds {
        return "Sign-in expired on \(dayAndWholeMonth(ends.date, in: zone))"
    }
    return connector.approvedAt == nil ? AccountWords.neverSignedIn : AccountWords.signedOutRow
}

/// The accounts a sign-in may pass to its command: the ones `connector.list`
/// gave.
public func listedServers(_ read: ReadState<ConnectorListReturns>) -> [String] {
    guard case .loaded(let answer) = read else { return [] }
    return answer.connectors.map(\.server)
}
