// The privacy page's words and those of "What left this Mac", as the canvas
// writes them on "SetPrivacy" and "PrivacyLeft", with the app's own for a
// count of each way out, since the record gives counts and kinds only.

import LinkRecords
import Words

/// The privacy page's words.
public enum SetPrivacyWords {
    /// The page's title.
    public static let title: AppWords = "Privacy"
    /// The first group.
    public static let leaves: AppWords = "What leaves this Mac"
    /// Its first row.
    public static let today: AppWords = "Today"
    /// Today's sum when nothing left.
    public static let nothingLeft: AppWords = "Nothing left this Mac today."
    /// The switch's row.
    public static let keepHere: AppWords = "Keep all work on this Mac"
    /// Under it while it is off.
    public static let keepHereOff: AppWords =
        "Off. No paid-model call, web read, account tool or push while it is on."
    /// Its value while off.
    public static let off: AppWords = "Off"
    /// Its value while on.
    public static let on: AppWords = "On"
    /// Under it while it is on.
    public static func keepHereOn(since: AppWords?, held: Int) -> AppWords {
        let start: AppWords = since.map { "On since \($0)." } ?? "On."
        switch held {
        case 0: return start + " Nothing is waiting."
        case 1: return start + " 1 piece of work waits."
        default: return start + " \(countWords(held)) pieces of work wait."
        }
    }
    /// The second group.
    public static let yourData: AppWords = "Your data"
    /// Its first row.
    public static let saved: AppWords = "Saved chats and records"
    /// Under it.
    public static let savedDetail: AppWords =
        "On this Mac only. Export or delete a chat from its own menu."
    /// Its second row.
    public static let secrets: AppWords = "Secrets"
    /// Under it.
    public static let secretsDetail: AppWords =
        "In your Mac's Keychain, beside the sign-ins of your accounts and web sites. Never "
        + "shown, and no tool or model sees one."
    /// The third group.
    public static let protection: AppWords = "Protection"
    /// Its row.
    public static let protected: AppWords = "How you are protected"
    /// Under it.
    public static let protectedDetail: AppWords =
        "What always holds, what catches most cases, and a drill to watch them"

    /// The ways out in the order a sum names them.
    static let order: [OutwardKind] = [
        .modelCall, .connectorCall, .pageRead, .webSearch, .phoneMessage, .push, .other,
        .heartbeat,
    ]

    /// Today's sum by kind, as one sentence: "41 calls to a paid model, 15
    /// web pages, and check-ins to your heartbeat service." A kind this app
    /// does not know is counted as sent by a tool.
    static func sums(_ sums: [String: Int]) -> AppWords {
        var counts: [OutwardKind: Int] = [:]
        for (name, count) in sums where count > 0 {
            let kind = OutwardKind(rawValue: name)
            counts[order.contains(kind) ? kind : .other, default: 0] += count
        }
        let parts = order.compactMap { kind in counts[kind].map { part(kind, count: $0) } }
        guard let last = parts.last else { return nothingLeft }
        let first = parts.dropLast()
        guard !first.isEmpty else { return last + "." }
        return first.dropFirst().reduce(first[first.startIndex]) { $0 + ", " + $1 }
            + ", and \(last)."
    }

    private static func part(_ kind: OutwardKind, count: Int) -> AppWords {
        // The check-ins carry nothing, so their count is left out.
        guard kind != .heartbeat else { return "check-ins to your heartbeat service" }
        if case .words(let words) = what(kind, count: count) { return words }
        return "\(countWords(count)) sent by a tool"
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

/// The words of "What left this Mac".
public enum PrivacyLeftWords {
    /// The page's title.
    public static let title: AppWords = "What left this Mac"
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
    public static let nothing: AppWords = "Nothing left this Mac in this time."
}
