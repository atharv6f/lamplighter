// The privacy page's words and those of the list of all that left this Mac,
// with the app's own for a count of each way out, since the record gives
// counts and kinds only.

import LinkRecords
import Words

/// The privacy page's words.
public enum SetPrivacyWords {
    /// The page's title.
    public static let title: AppWords = "Privacy"
    /// The switch that keeps everything on this Mac.
    public static let offline: AppWords = KeepHereWords.title
    /// The row that says whether approvals are signed with a key of this Mac.
    public static let signing: AppWords = "Sign approvals with this Mac's key"
    /// What left today.
    public static let sentToday: AppWords = "Sent from this Mac today"
    /// Its one row when nothing did.
    public static let nothing: AppWords = "Nothing"
    /// The row that opens every day's.
    public static let allDays: AppWords = "All days"
    /// The row that opens the saved keys and passwords.
    public static let savedKeys: AppWords = "Saved keys"

    /// Under the switch: what waits for it to be switched off, or what it does
    /// while nothing waits.
    static func offline(held: Int) -> AppWords {
        guard held > 0 else { return KeepHereWords.offLine }
        return held == 1 ? "1 thing is waiting" : "\(countWords(held)) things are waiting"
    }

    /// A place something went, by the name the owner knows.
    public static func name(_ place: SetPrivacyPlace) -> ShownValue {
        switch place {
        case .model(let provider):
            companies[provider].map(ShownValue.words) ?? .notKnown(RecordText(provider))
        case .websites: .words("Websites")
        case .account(let server):
            accountEntry(serviceOfAccount(server)).map { .words($0.name) }
                ?? .notKnown(RecordText(ToolNames.readable(server)))
        case .phone: .words("Your phone")
        case .heartbeat: .words("Heartbeat service")
        case .push: .words("Git")
        case .other: .words("Other tools")
        }
    }

    /// The companies of the paid models, by the name a request is saved with.
    private static let companies: [String: AppWords] = [
        "anthropic": "Anthropic", "openai": "OpenAI", "google": "Google",
        "openrouter": "OpenRouter",
    ]

    /// How much went to one place: "15 pages, 2 searches".
    static func howMuch(_ sums: [OutwardSum]) -> AppWords {
        let parts = sums.map(part)
        return parts.dropFirst().reduce(parts.first ?? "") { $0 + ", " + $1 }
    }

    private static func part(_ sum: OutwardSum) -> AppWords {
        let (one, many): (AppWords, AppWords) =
            switch sum.outwardKind {
            case .modelCall, .phoneMessage: ("message", "messages")
            case .pageRead: ("page", "pages")
            case .webSearch: ("search", "searches")
            case .connectorCall:
                sum.changes ? ("change", "changes") : ("look-up", "look-ups")
            case .heartbeat: ("check-in", "check-ins")
            case .push: ("push", "pushes")
            default: ("time", "times")
            }
        return countWords(sum.count) + " " + (sum.count == 1 ? one : many)
    }

    /// How many and how they left: "27 calls to a paid model".
    static func what(_ kind: OutwardKind, count: Int) -> ShownValue {
        let one = count == 1
        let n = countWords(count)
        switch kind {
        case .modelCall:
            return .words(one ? "1 call to a paid model" : "\(n) calls to a paid model")
        case .pageRead: return .words(one ? "1 web page" : "\(n) web pages")
        case .webSearch: return .words(one ? "1 web search" : "\(n) web searches")
        case .connectorCall:
            return .words(one ? "1 account tool call" : "\(n) account tool calls")
        case .phoneMessage:
            return .words(one ? "1 message to your phone" : "\(n) messages to your phone")
        case .heartbeat:
            return .words(
                one
                    ? "1 check-in to your heartbeat service"
                    : "\(n) check-ins to your heartbeat service")
        case .push: return .words(one ? "1 push" : "\(n) pushes")
        case .other: return .words(one ? "1 sent by a tool" : "\(n) sent by a tool")
        default: return .notKnown(RecordText(kind.rawValue, look: .mono))
        }
    }
}

/// The words of "Sent from this Mac".
public enum PrivacyLeftWords {
    /// The page's title.
    public static let title: AppWords = "Sent from this Mac"
    /// The periods' menu.
    public static let period: [PrivacyLeftPeriod: AppWords] = [
        .today: "Today", .lastSevenDays: "The last 7 days",
    ]
    /// The kinds' menu, everything first.
    public static let everything: AppWords = "Everything"
    /// Each kind in the kinds' menu.
    public static let kind = WordTable<OutwardKind>([
        .modelCall: "Calls to a paid model",
        .pageRead: "Web pages",
        .webSearch: "Web searches",
        .connectorCall: "Account tools",
        .phoneMessage: "Messages to your phone",
        .heartbeat: "Check-ins to your heartbeat service",
        .push: "Pushes",
        .other: "Anything else",
    ])
    /// Before where it went.
    public static let to: AppWords = "To"
    /// Before the chat it belongs to.
    public static let chat: AppWords = "The chat"
    /// Before the rule that allowed it.
    public static let allowedBy: AppWords = "Allowed by"
    /// The control that reads the next page.
    public static let more: AppWords = "Show more"
    /// While nothing left in the period.
    public static let nothing: AppWords = "Nothing"
}
