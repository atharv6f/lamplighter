// The secrets the product uses, by their names in the Keychain, with
// the app's words for each. A step takes a secret's name only from this
// list, so a name the service gives that is not on it is shown and never
// passed to a command.

import Words

/// One of the secrets the product uses.
public enum SettingsSecret: String, Sendable, CaseIterable {
    /// The key of an Anthropic account.
    case anthropic
    /// The key of an OpenAI account.
    case openai
    /// The key of a Google account.
    case google
    /// The key of an OpenRouter account.
    case openrouter
    /// The bot's token, to reach the paired phone.
    case telegram
    /// The outside heartbeat service's address.
    case heartbeat
    /// The token a push to GitHub signs in with.
    case githubGit = "github_git"

    /// The secret's name, as its row says it.
    public var words: AppWords {
        switch self {
        case .anthropic: "Anthropic API key"
        case .openai: "OpenAI API key"
        case .google: "Google API key"
        case .openrouter: "OpenRouter API key"
        case .telegram: "Token for the phone"
        case .heartbeat: "Address for the heartbeat"
        case .githubGit: "Token for pushing to GitHub"
        }
    }

    /// What the secret is used for, under its name. A key whose name says it
    /// has none.
    public var use: AppWords? {
        switch self {
        case .anthropic, .openai, .google, .openrouter: nil
        case .telegram: "Used to reach your paired phone"
        case .heartbeat: "Used to tell the outside service that this Mac is alive"
        case .githubGit: "Used to push a branch of a repository, after your yes"
        }
    }

    /// The step's argument that names the secret, from the app's own list.
    public var argument: StepArgument {
        .name(rawValue, from: Self.allCases.map(\.rawValue))
    }
}

extension SettingsSecret {
    /// The keys of the companies whose models can be used, in the order the
    /// app offers them.
    public static let modelKeys: [SettingsSecret] = [
        .anthropic, .openai, .google, .openrouter,
    ]

    /// The company the key is of, or nil for a secret that is no model key.
    public var company: AppWords? {
        switch self {
        case .anthropic: "Anthropic"
        case .openai: "OpenAI"
        case .google: "Google"
        case .openrouter: "OpenRouter"
        case .telegram, .heartbeat, .githubGit: nil
        }
    }

    /// The company whose keys start as this one does, or nil for a start no
    /// company uses. OpenAI's start is the start of the other two as well, so
    /// it is looked at last.
    public static func modelKey(startingAs starts: (String) -> Bool) -> SettingsSecret? {
        let known: [(String, SettingsSecret)] = [
            ("sk-ant-", .anthropic), ("sk-or-", .openrouter), ("sk-", .openai),
            ("AIza", .google),
        ]
        return known.first { starts($0.0) }?.1
    }
}
