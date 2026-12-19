// One connector's page, built from `connector.get`. A connector whose tools
// wait for the owner's look shows the review: each tool that is new,
// changed or gone, the server's own words for a new one, the unchanged
// ones, and the approval of exactly the tools shown. Any other shows its
// tools with a switch each, and its sign-in.

import Foundation
import LinkRecords
import Words

/// What a connector's page shows.
public enum ConnectorPageState: Sendable, Equatable {
    /// The connector has not come.
    case loading
    /// It could not be read.
    case failed(ReadFailure)
    /// Its tools and its sign-in.
    case tools(ConnectorToolsPage)
    /// The review of its tools.
    case review(ConnectorReviewPage)
}

/// A connector's tools and its sign-in.
public struct ConnectorToolsPage: Sendable, Equatable {
    /// The connector's server.
    public let server: String
    /// The heading over its tools: "What Lamplighter may do in" and its
    /// name.
    public let heading: [MemoryPiece]
    /// Its tools, in the service's order.
    public let tools: [ToolRow]
    /// Its sign-in.
    public let signIn: ConnectorSignInRow
    /// Its state's line when it cannot be used for a reason the page does
    /// not otherwise show, such as its server not answering.
    public let warning: AppWords?
}

/// One tool's row.
public struct ToolRow: Sendable, Equatable, Identifiable {
    /// The name the model sees, which a switch sends.
    public let name: String
    /// What it does, in the harness's words when they are there, else the
    /// app's words for its kind of action.
    public let detail: ToolDetail
    /// Whether it is on, or nil for a tool no longer offered, which has no
    /// switch.
    public let on: Bool?

    /// The tool's name names the row.
    public var id: String { name }

    /// Its name as an owner page shows it, never the code's.
    public var shown: PlainName { ToolNames.name(name) }
}

/// What a tool does.
public enum ToolDetail: Sendable, Equatable {
    /// The harness's own words for what having it on allows.
    case allows(MarkedText)
    /// The app's words for its kind of action.
    case words(AppWords)
}

/// A connector's sign-in.
public struct ConnectorSignInRow: Sendable, Equatable {
    /// "Signed in since 2 November", or "Not signed in".
    public let title: AppWords
    /// Where the sign-in is kept and when it ends, or what not being
    /// signed in means.
    public let detail: AppWords
    /// Whether it is signed in, which draws "Sign out" in place of
    /// "Sign in".
    public let signedIn: Bool
}

/// The review of a connector's tools.
public struct ConnectorReviewPage: Sendable, Equatable {
    /// The connector's server.
    public let server: String
    /// The title: "Review" and its name.
    public let title: [MemoryPiece]
    /// Why the review is there.
    public let lead: [MemoryPiece]
    /// Each tool that is new, changed or gone since the approved copy.
    public let changed: [ReviewRow]
    /// The server's own words for each new tool, outside text.
    public let newWords: [ToolWords]
    /// The tools unchanged.
    public let unchanged: [ToolRow]
    /// The tools as shown, which the approval passes back.
    public let shown: Hash
}

/// One tool that changed since the approved copy.
public struct ReviewRow: Sendable, Equatable, Identifiable {
    /// The name the model sees.
    public let name: String
    /// How it changed.
    public let change: ToolChange
    /// "New:", "Changed:" or "Gone:".
    public let label: AppWords
    /// What it does.
    public let detail: ToolDetail
    /// Its switch, for a tool still offered: a new tool is off until the
    /// owner turns it on.
    public let on: Bool?
    /// The server's words now and the words the owner approved, for a
    /// changed tool whose words changed.
    public let wordings: ToolWordings?

    /// The tool's name names the row.
    public var id: String { name }

    /// Its name as an owner page shows it, never the code's.
    public var shown: PlainName { ToolNames.name(name) }
}

/// A tool's words from its server, outside text.
public struct ToolWords: Sendable, Equatable, Identifiable {
    /// The name the model sees.
    public let name: String
    /// The server's words.
    public let words: MarkedText

    /// The tool's name names it.
    public var id: String { name }
}

/// A changed tool's words, before and now.
public struct ToolWordings: Sendable, Equatable {
    /// The words the owner approved.
    public let approved: MarkedText
    /// The words the server gives now.
    public let now: MarkedText
}

/// Builds a connector's page.
public func connectorPageState(_ read: ReadState<ConnectorGetReturns>, zone: DrawingZone)
    -> ConnectorPageState
{
    switch read {
    case .notAsked, .loading: return .loading
    case .failed(let failure): return .failed(failure)
    case .loaded(let answer):
        switch answer.connector.state {
        case .heldBack, .notApproved: return .review(reviewPage(answer, zone: zone))
        default: return .tools(toolsPage(answer, zone: zone))
        }
    }
}

private func toolsPage(_ answer: ConnectorGetReturns, zone: DrawingZone) -> ConnectorToolsPage {
    let connector = answer.connector
    return ConnectorToolsPage(
        server: connector.server,
        heading: [.words("What Lamplighter may do in "), .record(RecordText(connector.server))],
        tools: answer.tools.map(toolRow), signIn: signInRow(connector, zone: zone),
        warning: warning(connector.state))
}

private func toolRow(_ tool: ConnectorTool) -> ToolRow {
    ToolRow(
        name: tool.name, detail: toolDetail(tool), on: tool.change == .gone ? nil : tool.on)
}

/// The harness's words for what a tool allows, else the app's words for
/// its kind of action. The kind is Lamplighter's own mapping, never the
/// server's word.
func toolDetail(_ tool: ConnectorTool) -> ToolDetail {
    if tool.change == .gone { return .words("No longer offered") }
    if let allows = tool.allows { return .allows(allows) }
    let kind: AppWords
    switch tool.actionClass {
    case .read: kind = "A read"
    case .reversibleWrite: kind = "A change that can be undone"
    case .compensable: kind = "A change another action can make up for"
    case .irreversible: kind = "A change that cannot be undone"
    case .externalMessage: kind = "Sends a message to someone"
    default: kind = "A kind of action this app does not know"
    }
    // A message is seen by someone else by its nature; for any other kind
    // it is worth saying.
    guard tool.seenByOthers, tool.actionClass != .externalMessage else { return .words(kind) }
    return .words(kind + ". Someone else can see it")
}

private func signInRow(_ connector: Connector, zone: DrawingZone) -> ConnectorSignInRow {
    guard let since = connector.signedInSince else {
        return ConnectorSignInRow(
            title: "Not signed in", detail: "Lamplighter cannot use it until you sign in.",
            signedIn: false)
    }
    let kept: AppWords = "Kept in your Keychain."
    return ConnectorSignInRow(
        title: "Signed in since \(MemoryDays.day(since.date, in: zone))",
        detail: connector.signInEnds.map {
            kept + " It ends on \(MemoryDays.day($0.date, in: zone))."
        } ?? kept,
        signedIn: true)
}

/// What the page says for a state its rows do not show.
private func warning(_ state: ConnectorState) -> AppWords? {
    switch state {
    case .ready, .signInNeeded: nil
    case .down: "Its server does not answer, so Lamplighter cannot use it now."
    default: "It is in a state this app does not know, so Lamplighter may not use it."
    }
}

private func reviewPage(_ answer: ConnectorGetReturns, zone: DrawingZone) -> ConnectorReviewPage {
    let connector = answer.connector
    let name = MemoryPiece.record(RecordText(connector.server))
    let changed = answer.tools.filter { $0.change != .same }
    return ConnectorReviewPage(
        server: connector.server, title: [.words("Review "), name],
        lead: reviewLead(connector, name: name, zone: zone),
        changed: changed.map(reviewRow),
        newWords: changed.filter { $0.change == .new }.map {
            ToolWords(name: $0.name, words: $0.description)
        },
        unchanged: answer.tools.filter { $0.change == .same }.map(toolRow),
        shown: connector.toolsHash)
}

private func reviewLead(_ connector: Connector, name: MemoryPiece, zone: DrawingZone)
    -> [MemoryPiece]
{
    guard connector.state == .heldBack else {
        return [
            .words("Lamplighter cannot use "), name,
            .words(" until you have looked at its tools and approved them."),
        ]
    }
    let since: AppWords =
        connector.approvedAt.map {
            " since you approved them on \(MemoryDays.day($0.date, in: zone))"
        }
        ?? " since you approved them"
    return [
        name, .words(" changed its tools\(since). Lamplighter cannot use "), name,
        .words(" until you have looked."),
    ]
}

private func reviewRow(_ tool: ConnectorTool) -> ReviewRow {
    let label: AppWords
    switch tool.change {
    case .new: label = "New:"
    case .gone: label = "Gone:"
    default: label = "Changed:"
    }
    var wordings: ToolWordings?
    if tool.change == .changed, let approved = tool.approvedDescription {
        wordings = ToolWordings(approved: approved, now: tool.description)
    }
    return ReviewRow(
        name: tool.name, change: tool.change, label: label, detail: toolDetail(tool),
        on: tool.change == .gone ? nil : tool.on, wordings: wordings)
}
