// The step that offers five apps to connect, one lamp for each. An app that is
// connected has its lamp lit.

import LinkRecords
import Words

/// The apps the step offers, in the order their lamps stand.
public enum SetUpApp: String, Sendable, CaseIterable {
    case gmail, calendar, slack, notion, github

    /// The page that connects it, the same one as under Connections.
    public var opens: Route { .addAccount(service: rawValue) }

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

    /// What Lamplighter says.
    public var says: AppWords {
        guard let newest else { return SetUpWords.pickAnApp }
        return connected.count == SetUpApp.allCases.count
            ? SetUpWords.lastConnected(newest.sign) : SetUpWords.connected(newest.sign)
    }
}

/// Builds the step from the accounts. Until they are read no lamp is lit.
public func setUpAppsState(_ listed: ReadState<ConnectorListReturns>) -> SetUpAppsState {
    let accounts = (listed.answer?.connectors ?? []).filter {
        $0.approvedAt != nil && ![.signInNeeded, .heldBack, .notApproved].contains($0.state)
    }
    let newest = accounts.filter { SetUpApp(rawValue: $0.service) != nil }
        .max { ($0.approvedAt?.date ?? .distantPast) < ($1.approvedAt?.date ?? .distantPast) }
    return SetUpAppsState(
        connected: Set(accounts.compactMap { SetUpApp(rawValue: $0.service) }),
        newest: newest.flatMap { SetUpApp(rawValue: $0.service) })
}
