// The three secrets the product uses, by their names in the Keychain, with
// the app's words for each. A step takes a secret's name only from this
// list, so a name the service gives that is not on it is shown and never
// passed to a command.

import Words

/// One of the secrets the product uses.
public enum SettingsSecret: String, Sendable, CaseIterable {
    /// The key for the paid model.
    case anthropic
    /// The bot's token, to reach the paired phone.
    case telegram
    /// The outside heartbeat service's address.
    case heartbeat

    /// The secret's name, as its row says it.
    public var words: AppWords {
        switch self {
        case .anthropic: "Key for the paid model"
        case .telegram: "Token for the phone"
        case .heartbeat: "Address for the heartbeat"
        }
    }

    /// What the secret is used for, under its name.
    public var use: AppWords {
        switch self {
        case .anthropic: "Used for every call to the paid model"
        case .telegram: "Used to reach your paired phone"
        case .heartbeat: "Used to tell the outside service that this Mac is alive"
        }
    }

    /// The step's argument that names the secret, from the app's own list.
    public var argument: StepArgument {
        .name(rawValue, from: Self.allCases.map(\.rawValue))
    }
}
