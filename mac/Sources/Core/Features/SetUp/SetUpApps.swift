// The step that offers five apps to connect, one lamp for each. An app that is
// connected has its lamp lit.

import LinkRecords
import Words

/// The apps the step offers, in the order their lamps stand.
public enum SetUpApp: String, Sendable, CaseIterable {
    case gmail, calendar, slack, notion, github

    /// The word on its sign.
    public var sign: AppWords {
        switch self {
        case .gmail: "Gmail"
        case .calendar: "Calendar"
        case .slack: "Slack"
        case .notion: "Notion"
        case .github: "GitHub"
        }
    }
}

/// The step as one value.
public struct SetUpAppsState: Sendable, Equatable {
    /// The apps whose lamps are lit.
    public let connected: Set<SetUpApp>
    /// The one connected last, which the words name.
    public let newest: SetUpApp?
    /// The accounts that are there and not connected yet, by their app: one
    /// signed in to and not approved, or whose sign-in has ended.
    let begun: [SetUpApp: String]

    /// The page a press on an app's sign opens, the same one as under
    /// Connections: the account that was begun, or a new one.
    public func opens(_ app: SetUpApp) -> Route {
        begun[app].map { .connector(server: $0) } ?? .addAccount(service: app.rawValue)
    }

    /// What Lamplighter says.
    public var says: AppWords {
        guard let newest else { return SetUpWords.pickAnApp }
        return connected.count == SetUpApp.allCases.count
            ? SetUpWords.lastConnected(newest.sign) : SetUpWords.connected(newest.sign)
    }
}

/// Builds the step from the accounts. Until they are read no lamp is lit.
public func setUpAppsState(_ listed: ReadState<ConnectorListReturns>) -> SetUpAppsState {
    let all = listed.answer?.connectors ?? []
    func isConnected(_ account: Connector) -> Bool {
        account.approvedAt != nil
            && ![.signInNeeded, .heldBack, .notApproved].contains(account.state)
    }
    let accounts = all.filter(isConnected)
    let begun = all.filter { !isConnected($0) }.compactMap { account in
        SetUpApp(rawValue: account.service).map { ($0, account.server) }
    }
    let newest = accounts.filter { SetUpApp(rawValue: $0.service) != nil }
        .max { ($0.approvedAt?.date ?? .distantPast) < ($1.approvedAt?.date ?? .distantPast) }
    return SetUpAppsState(
        connected: Set(accounts.compactMap { SetUpApp(rawValue: $0.service) }),
        newest: newest.flatMap { SetUpApp(rawValue: $0.service) },
        begun: Dictionary(begun) { first, _ in first })
}
