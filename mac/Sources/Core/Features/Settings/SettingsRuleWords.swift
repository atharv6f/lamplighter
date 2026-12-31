// The words of a rule and of a kind of work on the permissions page: what it
// decides and what it is for.

import LinkRecords
import Words

/// The words of a rule.
public enum SettingsRuleWords {
    /// What is decided, as its menu says it.
    public static let decision = WordTable<Decision>([
        .allow: "Allow",
        .ask: "Ask",
        .deny: "Never",
    ])

    /// The three to choose from, in the menu's order.
    public static let decisions: [Decision] = [.allow, .ask, .deny]

    /// A kind of action, as a rule for it is drawn.
    public static let kind = WordTable<ActionClass>([
        .read: "Anything that only reads",
        .reversibleWrite: "Changes that Undo puts back",
        .compensable: "Changes that can be made good",
        .irreversible: "Anything that can't be undone",
        .externalMessage: "Messages to other people",
    ])

    /// Before a command's words.
    public static let command: AppWords = "The command"
    /// Before a tool's name.
    public static let tool: AppWords = "The tool"
}
