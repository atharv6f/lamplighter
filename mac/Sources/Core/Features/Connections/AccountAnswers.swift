// The three answers an account's page gives for each thing Lamplighter can do
// there, the three ways an account is used, and why a call goes to the account
// it goes to, each with its words.

import LinkRecords
import Words

/// The words of an account's answers and of when it is used.
public enum AccountChoices {
    /// What a run may do with a tool.
    public static let answer = WordTable<AccountAnswer>([
        .allow: "Allow",
        .ask: "Ask",
        .never: "Never",
    ])
    /// When Lamplighter uses an account.
    public static let use = WordTable<AccountUse>([
        .fits: "When it fits",
        .named: "Only when I name it",
        .private: "Only with a model on this Mac",
    ])
    /// Why a call goes to an account, on the card that asks for it.
    public static let why = WordTable<AccountWhy>([
        .named: "You said so",
        .there: "It's there",
        .chat: "This chat uses it",
        .people: "You write to them from it",
        .main: "It's your main account",
    ])
    /// The ways an account is used, in the order a list shows them.
    public static let uses: [AccountUse] = [.fits, .named, .private]
}

extension ToolLine {
    /// The answers the owner may give for the row. One that always asks has
    /// no "Allow", since the service would refuse it.
    public var choices: [AccountAnswer] {
        mayAllow ? [.allow, .ask, .never] : [.ask, .never]
    }

    /// The row's answer, for each tool behind it.
    func answered(_ answer: AccountAnswer) -> [ToolAnswer] {
        names.map { ToolAnswer(tool: $0, answer: answer) }
    }
}

/// What the owner picks on a page before any of it is saved: each tool's
/// answer, as the page first showed it until they change it.
public struct PickedAnswers: Sendable, Equatable {
    private var picked: [String: AccountAnswer] = [:]

    /// Nothing changed yet.
    public init() {}

    /// The answer the row shows.
    public func answer(of line: ToolLine) -> AccountAnswer {
        picked[line.id] ?? line.answer
    }

    /// The owner picked an answer for the row.
    public mutating func pick(_ answer: AccountAnswer, for line: ToolLine) {
        for name in line.names { picked[name] = answer }
    }

    /// Every row's answer, as an approval sends them.
    public func all(of lines: [ToolLine]) -> [ToolAnswer] {
        lines.flatMap { $0.answered(answer(of: $0)) }
    }

    /// Whether nothing could be used with these answers.
    public func allowsNothing(of lines: [ToolLine]) -> Bool {
        lines.allSatisfy { answer(of: $0) == .never }
    }
}
