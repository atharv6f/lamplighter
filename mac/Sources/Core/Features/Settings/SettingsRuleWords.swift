// The words of a rule on the two permissions pages: what it decides and
// what it is for. "Never" is the canvas's word for a rule that refuses.

import LinkRecords
import Words

/// The words of a rule.
public enum SettingsRuleWords {
    /// What a rule decides, as its menu says it.
    public static let decision = WordTable<Decision>([
        .allow: "Allow",
        .ask: "Ask",
        .deny: "Never",
        .skipped: "Not reached",
    ])

    /// The three a rule may decide, in the menu's order.
    public static let decisions: [Decision] = [.allow, .ask, .deny]

    /// A kind of action, as a rule for it is drawn.
    public static let kind = WordTable<ActionClass>([
        .read: "Anything that only reads",
        .reversibleWrite: "A change that undo puts back",
        .compensable: "A change a second action can make up for",
        .irreversible: "An action that cannot be undone",
        .externalMessage: "A message sent to someone",
    ])

    /// Before a command's words.
    public static let runCommand: AppWords = "Run the command"
    /// Before a tool's name.
    public static let useTool: AppWords = "Use the tool"

    /// The three things a new rule may be for, as the form offers them.
    public static let formKind: [SettingsRuleForm.Kind: AppWords] = [
        .command: "A command's first words",
        .tool: "A tool, by its name",
        .kind: "A kind of action",
    ]
}
