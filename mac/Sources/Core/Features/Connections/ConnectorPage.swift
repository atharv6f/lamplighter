// One account's page, built from `connector.list` and `connector.get`. An
// account that is not signed in shows how to sign in. One that is signed in
// for the first time shows what Lamplighter may do there, to answer for. A
// connected one shows the same with its sign-in, and one whose tools changed
// shows what changed, to look over before it is used again.

import Foundation
import LinkRecords
import Words

/// What an account's page shows.
public enum ConnectorPageState: Sendable, Equatable {
    /// The account has not come.
    case loading
    /// It could not be read.
    case failed(ReadFailure)
    /// There is no such account, as after another window disconnected it.
    case notHere
    /// How to sign in.
    case signIn(AccountHead, SignInPage)
    /// What Lamplighter may do there, to answer for the first time.
    case choose(ChoosePage)
    /// What it may do there, and its sign-in.
    case connected(ConnectedPage)
    /// What changed in its tools.
    case review(ConnectorReviewPage)
}

/// The first answers to what Lamplighter may do in an account.
public struct ChoosePage: Sendable, Equatable {
    /// The account.
    public let head: AccountHead
    /// The name to offer the owner for it, which they may change.
    public let name: String
    /// What there is to answer for.
    public let tools: AccountTools
    /// What cannot be done there whatever is allowed.
    public let limit: AppWords?
    /// The tools as shown, which the approval passes back.
    public let shown: Hash
    /// Whether the account's server does not answer, so that nothing can be
    /// allowed yet.
    public let notAnswering: Bool
    /// What still works once it is disconnected, when something does.
    public let kept: AppWords?
}

/// A connected account.
public struct ConnectedPage: Sendable, Equatable {
    /// The account.
    public let head: AccountHead
    /// Its name as the owner gave it, for the field that changes it.
    public let name: String
    /// Why it cannot be used now, or nil while it can.
    public let trouble: AppWords?
    /// When Lamplighter uses it.
    public let use: AccountUse
    /// Whether it is its app's main account, or nil while the app has no
    /// other to choose between.
    public let main: MainAccount?
    /// A question to try, for an account that works.
    public let example: AppWords?
    /// What Lamplighter may do there.
    public let tools: AccountTools
    /// What cannot be done there whatever is allowed.
    public let limit: AppWords?
    /// Its sign-in.
    public let signIn: ConnectorSignInRow
    /// How to sign in again, which says how that is waited for.
    public let signInPage: SignInPage
    /// How to sign in again where something must be typed for it, such as a
    /// new token. Nil where the browser is all it takes.
    public let renew: SignInPage?
    /// What still works once it is disconnected, when something does.
    public let kept: AppWords?
}

/// The switch that makes an account its app's main one.
public struct MainAccount: Sendable, Equatable {
    /// "Main Gmail account".
    public let title: [MemoryPiece]
    /// Whether it is.
    public let isOn: Bool
    /// Whether the owner can turn it on. The main account stops being it only
    /// when another one is made so, and only one used when it fits can be.
    public let canTurnOn: Bool
}

/// A connector's sign-in.
public struct ConnectorSignInRow: Sendable, Equatable {
    /// "Signed in on November 2".
    public let title: AppWords
    /// When it ends, when that is known.
    public let detail: AppWords?
    /// Whether the owner can sign in again. An account that needs no sign-in
    /// has none.
    public let canSignIn: Bool
}

/// The review of a connector's tools.
public struct ConnectorReviewPage: Sendable, Equatable {
    /// The account.
    public let head: AccountHead
    /// Each tool that is new, changed or gone since the approved copy.
    public let changed: [ReviewRow]
    /// The tools unchanged.
    public let unchanged: AccountTools
    /// The tools as shown, which the approval passes back.
    public let shown: Hash
    /// What still works once it is disconnected, when something does.
    public let kept: AppWords?
}

/// One tool that changed since the approved copy.
public struct ReviewRow: Sendable, Equatable, Identifiable {
    /// The tool, with its answer. A new one is never used until the owner
    /// answers for it.
    public let line: ToolLine
    /// How it changed.
    public let change: ToolChange
    /// "New:", "Changed:" or "Removed:".
    public let label: AppWords
    /// What it does.
    public let detail: AppWords?
    /// The words the owner approved, for a changed tool whose words changed.
    public let approved: MarkedText?
    /// What else the server changed in it, such as its inputs, as the lines
    /// of a diff.
    public let otherChanges: MarkedText?
    /// Said when only the start of those changes is here: a server could
    /// put the one that matters past the end.
    public var changesNote: AppWords? {
        otherChanges?.cut == true ? ConnectionsWords.changesCut : nil
    }

    /// The tool's name names the row.
    public var id: String { line.id }
}

/// Builds an account's page. `got` is the account's own read.
public func connectorPageState(
    _ server: String, listed: ReadState<ConnectorListReturns>,
    got: ReadState<ConnectorGetReturns>, zone: DrawingZone
) -> ConnectorPageState {
    switch listed {
    case .notAsked, .loading: return .loading
    case .failed(let failure): return .failed(failure)
    case .loaded(let list):
        guard let connector = list.connectors.first(where: { $0.server == server }) else {
            return .notHere
        }
        let offered = list.offered?.first { $0.service == connector.service }
        let page = signInPage(connector, offered: offered, zone: zone)
        if connector.state == .signInNeeded { return .signIn(AccountHead(connector), page) }
        let others = list.connectors.filter {
            $0.service == connector.service && $0.server != server && $0.approvedAt != nil
        }
        return toolsState(got, signIn: page, isOnly: others.isEmpty, zone: zone)
    }
}

private func toolsState(
    _ got: ReadState<ConnectorGetReturns>, signIn: SignInPage, isOnly: Bool, zone: DrawingZone
) -> ConnectorPageState {
    switch got {
    case .notAsked, .loading: return .loading
    case .failed(let failure): return .failed(failure)
    case .loaded(let answer):
        let connector = answer.connector
        let head = AccountHead(connector)
        switch connector.state {
        // The list still has the sign-in this read already misses. It is
        // read again by itself, and the page then shows how to sign in.
        case .signInNeeded: return .loading
        case .heldBack: return .review(reviewPage(answer, head: head))
        case _ where connector.approvedAt == nil: return .choose(choosePage(answer, head: head))
        default:
            return .connected(connectedPage(answer, signIn: signIn, isOnly: isOnly, zone: zone))
        }
    }
}

private func choosePage(_ answer: ConnectorGetReturns, head: AccountHead) -> ChoosePage {
    ChoosePage(
        head: head, name: answer.connector.name, tools: accountTools(answer.tools, of: head),
        limit: accountEntry(head.app.service)?.limit, shown: answer.connector.toolsHash,
        notAnswering: answer.connector.state == .down,
        kept: accountEntry(head.app.service)?.kept)
}

private func connectedPage(
    _ answer: ConnectorGetReturns, signIn: SignInPage, isOnly: Bool, zone: DrawingZone
) -> ConnectedPage {
    let connector = answer.connector
    let head = AccountHead(connector)
    let entry = accountEntry(head.app.service)
    return ConnectedPage(
        head: head, name: connector.name, trouble: trouble(connector.state), use: connector.use,
        main: isOnly ? nil : mainAccount(connector, of: head.app),
        example: connector.state == .ready ? entry?.example : nil,
        tools: accountTools(answer.tools, of: head), limit: entry?.limit,
        signIn: signInRow(connector, zone: zone),
        signInPage: signIn, renew: signIn.typed == .nothing ? nil : signIn.renewing,
        kept: entry?.kept)
}

private func mainAccount(_ connector: Connector, of app: AppHead) -> MainAccount {
    MainAccount(
        title: [.words("Main "), .record(app.title), .words(" account")], isOn: connector.main,
        canTurnOn: !connector.main && connector.use == .fits)
}

private func trouble(_ state: ConnectorState) -> AppWords? {
    switch state {
    case .ready: nil
    case .down: AccountWords.notAnswering
    default: AccountWords.unknownState
    }
}

private func signInRow(_ connector: Connector, zone: DrawingZone) -> ConnectorSignInRow {
    let title: AppWords =
        connector.signedInSince.map { "Signed in on \(dayAndWholeMonth($0.date, in: zone))" }
        ?? "No sign-in needed"
    return ConnectorSignInRow(
        title: title,
        detail: connector.signInEnds.map { "Expires on \(dayAndWholeMonth($0.date, in: zone))" },
        canSignIn: connector.signedInSince != nil)
}

private func reviewPage(_ answer: ConnectorGetReturns, head: AccountHead) -> ConnectorReviewPage {
    let changed = answer.tools.filter { $0.change != .same }
    return ConnectorReviewPage(
        head: head,
        changed: changed.map(reviewRow),
        unchanged: accountTools(answer.tools.filter { $0.change == .same }, of: head),
        shown: answer.connector.toolsHash, kept: accountEntry(head.app.service)?.kept)
}

private func reviewRow(_ tool: ConnectorTool) -> ReviewRow {
    let label: AppWords
    switch tool.change {
    case .new: label = "New:"
    case .gone: label = "Removed:"
    default: label = "Changed:"
    }
    return ReviewRow(
        line: toolLine(tool, answer: tool.change == .new ? .never : tool.answer),
        change: tool.change, label: label, detail: toolDetail(tool),
        approved: tool.change == .changed ? tool.approvedDescription : nil,
        otherChanges: tool.otherChanges)
}
