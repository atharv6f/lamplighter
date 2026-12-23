// The accounts whose models can be used, by what the service and the Keychain
// call them. The app has its own name for a few companies. Every other
// account's name comes from the service: a provider on its list, or the host
// of an address the owner typed.

import Foundation
import LinkRecords
import Words

/// What an account is called on a page.
public enum AccountTitle: Sendable, Hashable {
    /// The app's own name for it.
    case words(AppWords)
    /// The service's name for it.
    case record(RecordText)
}

/// The owner's ChatGPT plan among the accounts. It has a sign-in in the
/// browser where the others have a key.
public enum ChatGptPlan {
    /// What the service and the Keychain call it.
    public static let name = "chatgpt"
    /// Whose models it gives, which the accounts are called by.
    static let company: AppWords = "OpenAI"
}

/// A line that names an account, for a view to draw as one text.
public struct AccountLine: Sendable, Equatable {
    /// What is before the name.
    public let before: AppWords
    /// The name.
    public let account: AccountTitle
    /// What is after it.
    public let after: AppWords
}

/// Whose key is added.
public enum AccountChoice: Sendable, Equatable {
    /// One of the companies people know best.
    case company(SettingsSecret)
    /// Another provider, found by its name.
    case provider(OtherProvider)
    /// The one at an address the owner types.
    case address
}

extension OtherProvider {
    /// Its name.
    public var title: RecordText { RecordText(label) }

    /// The host its key is sent to, which tells apart two of one name.
    public var host: RecordText {
        RecordText(plainHost, look: .host)
    }

    fileprivate var plainHost: String { URLComponents(string: address)?.host ?? address }
}

extension ModelProvider {
    /// Whether it is the owner's ChatGPT plan.
    var isPlan: Bool { name == ChatGptPlan.name }

    /// What it is called on a page.
    var title: AccountTitle {
        if isPlan { return .words(ChatGptPlan.company) }
        return SettingsSecret(rawValue: name)?.company.map(AccountTitle.words)
            ?? .record(RecordText(label))
    }

    /// Whether the owner added it, beside the companies the app knows.
    var isAdded: Bool { !isPlan && SettingsSecret(rawValue: name) == nil }
}

/// The providers whose name or host holds each word typed, those whose name
/// starts with it first.
public func providersFound(_ typed: String, in all: [OtherProvider]) -> [OtherProvider] {
    let typed = typed.lowercased().trimmingCharacters(in: .whitespaces)
    let words = typed.split(separator: " ")
    guard !words.isEmpty else { return [] }
    let found = all.filter { provider in
        let text = "\(provider.label) \(provider.plainHost)".lowercased()
        return words.allSatisfy(text.contains)
    }
    let first = found.filter { $0.label.lowercased().hasPrefix(typed) }
    return Array((first + found.filter { !first.contains($0) }).prefix(providersShown))
}

/// As many as are read at a glance. One more letter finds the rest.
private let providersShown = 6
