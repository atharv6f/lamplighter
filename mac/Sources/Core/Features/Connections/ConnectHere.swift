// Connecting an app where the work asked for it: over a chat's message box, or
// on a job's page. It goes through the same steps as the pages under
// Connections, in one card: how to sign in, what Lamplighter may do there, and
// then the work goes on by itself. Which step shows is the account's own state,
// so a card opened again goes on from where the owner left it.

import LinkRecords
import Observation
import Words

/// What the card shows once the owner pressed "Connect".
public enum ConnectHereStep: Sendable, Equatable {
    /// The accounts, or the one being connected, have not come.
    case loading
    /// They could not be read.
    case failed
    /// The service offers no app of this name.
    case notOffered
    /// How to sign in to a new account, a way for each key there is.
    case signIn(AppHead, [NewAccountWay])
    /// What Lamplighter may do in the account.
    case choose(ChoosePage)
    /// An account that is there and needs a look: its tools changed. Its own
    /// page shows what.
    case look(server: String)
    /// It is connected, and the work goes on.
    case connected
}

/// The account of the app the card goes on with: the one the owner made here,
/// or one they signed in to and got no further with, or one held back. Nil
/// when there is none, and a new one is to be made.
public func accountToFinish(
    of service: String, made: String?, listed: ReadState<ConnectorListReturns>
) -> String? {
    guard case .loaded(let list) = listed else { return made }
    if let made, list.connectors.contains(where: { $0.server == made }) { return made }
    let theirs = list.connectors.filter { $0.service == service }
    let begun = theirs.first { $0.approvedAt == nil && $0.state != .signInNeeded }
    return (begun ?? theirs.first { $0.state == .heldBack })?.server
}

/// Builds the card. `made` is the account the owner made in it, and `got` the
/// read of the account it goes on with.
public func connectHereStep(
    _ service: String, made: String?, listed: ReadState<ConnectorListReturns>,
    got: ReadState<ConnectorGetReturns>, zone: DrawingZone
) -> ConnectHereStep {
    guard let server = accountToFinish(of: service, made: made, listed: listed) else {
        return signInStep(service, listed: listed)
    }
    switch connectorPageState(server, listed: listed, got: got, zone: zone) {
    case .loading: return .loading
    case .failed: return .failed
    // Until its sign-in is taken the account has nothing to answer for.
    case .notHere, .signIn: return signInStep(service, listed: listed)
    case .choose(let page): return .choose(page)
    case .review: return .look(server: server)
    case .connected: return .connected
    }
}

private func signInStep(_ service: String, listed: ReadState<ConnectorListReturns>)
    -> ConnectHereStep
{
    switch addAccountState(service, listed: listed) {
    case .loading, .pick: return .loading
    case .failed: return .failed
    case .notOffered: return .notOffered
    case .signIn(let app, let ways): return .signIn(app, ways)
    }
}

/// What the owner must make of their own at the company before the first
/// sign-in, such as a key at Google. Nil when there is nothing to make. Those
/// steps are too long to stand over a message box, so a chat opens the page
/// that adds an account for them.
public func firstStepsNote(_ service: String, listed: ReadState<ConnectorListReturns>)
    -> AppWords?
{
    guard accountToFinish(of: service, made: nil, listed: listed) == nil,
        case .signIn(_, let ways) = signInStep(service, listed: listed), let way = ways.first,
        let company = accountEntry(service)?.company
    else { return nil }
    return switch way.page.typed {
    case .clientId: AccountWords.firstTimeApp(company)
    case .clientIdAndSecret: AccountWords.firstTime(company)
    case .token, .nothing: nil
    }
}

/// The words of an app that a chat or a job needs.
public enum ConnectHereWords {
    /// A chat's card: "Slack isn't connected".
    public static func notConnected(_ app: AppNeeded) -> [MemoryPiece] {
        [.record(RecordText(app.title)), .words(" isn't connected")]
    }
    /// A job's card, and the line of either in the side menu: "Connect Slack?".
    public static func connectIt(_ app: AppNeeded) -> [MemoryPiece] {
        [.words("Connect "), .record(RecordText(app.title)), .words("?")]
    }
    /// A job's card where an account is connected already.
    public static func useIt(_ app: AppNeeded) -> [MemoryPiece] {
        [.words("Let this job use "), .record(RecordText(app.title)), .words("?")]
    }
    /// The press of a chat's card: "Connect Slack".
    public static func connect(_ app: AppNeeded) -> [MemoryPiece] {
        [.words("Connect "), .record(RecordText(app.title))]
    }
    /// The press that leaves the app as it is, in a chat.
    public static let notNow: AppWords = "Not now"
    /// The press that lets a job do the rest for good.
    public static let goOnWithout: AppWords = "Go on without it"
    /// Under what an account just signed in to may do: opens its page, which
    /// can disconnect it.
    public static let notThisAccount: AppWords = "Not this account?"
    /// Opens the page of an account whose tools changed.
    public static let lookAtIt: AppWords = "Look at what changed"
    /// In the chat, once it is connected: "Slack's connected."
    public static func connected(_ app: AppNeeded) -> [MemoryPiece] {
        [.record(RecordText(app.title)), .words("'s connected.")]
    }
}
