// One of the owner's rules as the two permissions pages draw it: what it is
// for and what it decides. A rule is matched by a command's first words, by
// a tool, or by a kind of action, one of the three; a rule for one web site
// cannot be written.

import LinkRecords
import Words

/// A rule the owner tries before adding it: what "Try a rule" is opened
/// with. Its id is made when the owner asks to try it, so the trial and the
/// rule put afterwards are the same rule.
public struct SettingsRuleTried: Sendable, Hashable {
    let id: String
    let decision: Decision
    let match: SettingsRuleMatch

    /// The rule as the link writes it.
    var rule: Rule {
        switch match {
        case .command(let words, let tool):
            Rule(id: id, decision: decision, tool: tool, command: words, shipped: false)
        case .tool(let name):
            Rule(id: id, decision: decision, tool: name, shipped: false)
        case .kind(let kind):
            Rule(id: id, decision: decision, actionClass: kind, shipped: false)
        }
    }
}

extension SettingsRuleTried {
    /// A new rule's id: its own words, in the form the service takes: a
    /// letter first, then only a-z, 0-9 and _, at most 64 in all. The id is
    /// what a question the rule raises names, as "rule ask_date", so it is
    /// made from what the rule decides and is for, never a made-up code.
    /// An id the table holds already gets the first number that frees it.
    static func ruleId(
        for match: SettingsRuleMatch, deciding decision: Decision, taken: Set<String>
    ) -> String {
        let words: String =
            switch match {
            case .command(let words, _): words.joined(separator: " ")
            case .tool(let name): name
            case .kind(let kind): kind.rawValue
            }
        let made = idWords(decision.rawValue + " " + words)
        let first = String(made.prefix(60))
        var id = first
        var number = 2
        while taken.contains(id) {
            id = "\(first)_\(number)"
            number += 1
        }
        return id
    }

    /// A rule the service offered, to try as it was offered. Nil for one
    /// that matches by none of the three, which the app cannot draw.
    public init?(offered rule: Rule) {
        guard let match = SettingsRuleMatch(rule) else { return nil }
        self.init(id: rule.id, decision: rule.decision, match: match)
    }
}

/// The tool that runs the owner's commands. The service takes a command's
/// words only with a tool that runs commands, so a rule the owner writes
/// for a command is one for this tool.
let commandTool = "shell"

/// What a rule is for.
public enum SettingsRuleMatch: Sendable, Hashable {
    /// A command that starts with these words, run by this tool.
    case command([String], tool: String)
    /// A tool, by its name.
    case tool(String)
    /// A kind of action.
    case kind(ActionClass)
}

extension SettingsRuleMatch {
    /// What a rule is for, the most narrow of what it names first: a
    /// command's words are a use of the tool that runs commands. Nil for a
    /// rule that names none, which the app does not draw as a rule it knows.
    init?(_ rule: Rule) {
        if let words = rule.command, !words.isEmpty {
            self = .command(words, tool: rule.tool ?? commandTool)
        } else if let tool = rule.tool {
            self = .tool(tool)
        } else if let kind = rule.actionClass {
            self = .kind(kind)
        } else {
            return nil
        }
    }

    /// What the rule is for, as a row draws it.
    var shown: SettingsRuleShown {
        switch self {
        case .command(let words, _):
            .command(RecordText(words.joined(separator: " "), look: .mono))
        case .tool(let name): .tool(RecordText(name, look: .mono))
        case .kind(let kind): .kind(SettingsRuleWords.kind.shown(kind))
        }
    }
}

/// What a rule is for, as the pages draw it: the words of a command and the
/// name of a tool are the record's, drawn as code.
public enum SettingsRuleShown: Sendable, Equatable {
    /// "Run the command" and its words.
    case command(RecordText)
    /// "Use the tool" and its name.
    case tool(RecordText)
    /// A kind of action, in the app's words.
    case kind(ShownValue)
}

/// What the owner typed into "Add a rule", before it is tried.
public struct SettingsRuleForm: Sendable, Equatable {
    /// What the rule is for.
    public enum Kind: Sendable, Equatable, CaseIterable {
        /// A command's first words.
        case command
        /// A tool's name.
        case tool
        /// A kind of action.
        case kind
    }

    /// Which of the three the owner picked.
    public var kind: Kind = .command
    /// The command's words or the tool's name, as typed.
    public var typed = ""
    /// The kind of action, when that is the kind picked.
    public var actionClass: ActionClass = .read
    /// What the rule decides.
    public var decision: Decision = .ask

    /// An empty form.
    public init() {}

    /// What the typed form is for, or nil while it names nothing: a command
    /// with no words, or a tool's name that is empty or holds a space.
    var match: SettingsRuleMatch? {
        let words = typed.split(whereSeparator: \.isWhitespace).map(String.init)
        switch kind {
        case .command: return words.isEmpty ? nil : .command(words, tool: commandTool)
        case .tool: return words.count == 1 ? .tool(words[0]) : nil
        case .kind: return .kind(actionClass)
        }
    }

    /// Whether "Try it" may be pressed.
    public var canTry: Bool { match != nil }
}

/// Words as a rule's id holds them: lowercase a-z and 0-9, each run of
/// anything else one _, with none at either end.
private func idWords(_ words: String) -> String {
    var made = ""
    for character in words.lowercased() {
        if character.isASCII, character.isLetter || character.isNumber {
            made.append(character)
        } else if !made.hasSuffix("_") {
            made.append("_")
        }
    }
    return String(made.drop(while: { $0 == "_" }).reversed().drop(while: { $0 == "_" }).reversed())
}
