// One of the owner's rules as the permissions page draws it. A rule is matched
// by a command's first words, by a tool, or by a kind of action, one of the
// three.

import LinkRecords
import Words

/// What a rule is for: the words of a command are the record's, drawn as code;
/// a tool is named in words a person knows.
public enum SettingsRuleShown: Sendable, Equatable {
    /// "The command" and its words.
    case command(RecordText)
    /// "The tool" and its plain name.
    case tool(PlainName)
    /// A kind of action, in the app's words.
    case kind(ShownValue)
}

extension SettingsRuleShown {
    /// What a rule is for, the most narrow of what it names first: a command's
    /// words are a use of the tool that runs commands. A rule that
    /// names none of the three is drawn by its id: one that lets something
    /// through is never left out of the page that takes it back.
    init(_ rule: Rule) {
        if let words = rule.command, !words.isEmpty {
            self = .command(RecordText(words.joined(separator: " "), look: .mono))
        } else if let tool = rule.tool {
            self = .tool(ToolNames.name(tool))
        } else if let kind = rule.actionClass {
            self = .kind(SettingsRuleWords.kind.shown(kind))
        } else {
            self = .kind(.notKnown(RecordText(rule.id, look: .mono)))
        }
    }
}
