// The page that adds an account: the apps to pick from, then how to sign in to
// the one picked. Google's key works only for the person who made it, so where
// the owner has a key already, the page asks whose account this is first.

import Foundation
import LinkRecords
import Words

/// What the page that adds an account shows.
public enum AddAccountState: Sendable, Equatable {
    /// The list of apps has not come.
    case loading
    /// It could not be read.
    case failed(ReadFailure)
    /// The apps, to pick one.
    case pick([AppHead])
    /// The service offers no app of this name.
    case notOffered
    /// How to sign in to a new account of the app, a way for each key there
    /// is. There is always one, and it is the way with a new key when it is
    /// the only one.
    case signIn(AppHead, [NewAccountWay])
}

/// One way to sign in to a new account.
public struct NewAccountWay: Sendable, Equatable, Identifiable {
    /// The account whose key it uses, by id, or nil for a new key.
    public let keyOf: String?
    /// Who it is for: the person whose key that is, or nobody yet.
    public let person: RecordText?
    /// What the owner does.
    public let page: SignInPage

    /// The key's account names the way, and a new key is the way with none.
    public var id: String { keyOf ?? "" }
}

/// Builds the page. `service` is nil until the owner has picked an app.
public func addAccountState(_ service: String?, listed: ReadState<ConnectorListReturns>)
    -> AddAccountState
{
    switch listed {
    case .notAsked, .loading: return .loading
    case .failed(let failure): return .failed(failure)
    case .loaded(let list):
        let offered = list.offered ?? []
        guard let service else { return .pick(offered.map(AppHead.init)) }
        guard let offer = offered.first(where: { $0.service == service }) else {
            return .notOffered
        }
        return .signIn(AppHead(offer), newAccountWays(offer, among: list.connectors))
    }
}

private func newAccountWays(_ offer: OfferedConnector, among accounts: [Connector])
    -> [NewAccountWay]
{
    let app = AppHead(offer)
    let withAKey = offer.keysOf.compactMap { id in accounts.first { $0.server == id } }.map {
        NewAccountWay(
            keyOf: $0.server, person: AccountHead($0).person,
            page: signInPage(
                app, ended: nil, needs: .nothing, steps: offer.again,
                onBlocked: AccountWords.pickAnotherAccount))
    }
    let withANewKey = NewAccountWay(
        keyOf: nil, person: nil,
        page: signInPage(app, ended: nil, needs: offer.needs, steps: offer.steps))
    return withAKey + [withANewKey]
}
