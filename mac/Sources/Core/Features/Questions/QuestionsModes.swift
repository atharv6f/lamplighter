// The permission modes as the composer's chip and its list show them: the
// mode in words on the chip, each mode with what it lets Lamplighter do, a
// tick on the one in use, and, in a chat that has read outside text, what
// still holds when a looser mode is picked. The mode itself is the
// service's: the agent can never change it, and a change applies from the
// chat's next step.

import LinkRecords
import Words

/// The chip and the list of modes, as drawn.
public struct QuestionsModeMenu: Sendable, Equatable {
    /// The mode in use, as the chip says it.
    public let chip: ShownValue
    /// The three modes, strictest first.
    public let entries: [QuestionsModeEntry]
    /// What still holds in a looser mode, when the chat has read outside
    /// text and a looser mode than the one in use can be picked.
    public let outsideText: AppWords?
}

/// One mode in the list.
public struct QuestionsModeEntry: Sendable, Equatable {
    /// The mode it picks.
    public let mode: PermissionMode
    /// Its name.
    public let name: AppWords
    /// What it lets Lamplighter do.
    public let line: AppWords
    /// Whether it is the mode in use, which carries the tick.
    public let isInUse: Bool
}

/// The chip and the list for the mode in use, in a chat that has or has not
/// read outside text.
public func questionsModeMenu(inUse: PermissionMode, readOutside: Bool) -> QuestionsModeMenu {
    let entries = PermissionMode.known.map { mode in
        QuestionsModeEntry(
            mode: mode, name: QuestionsModeWords.name(mode), line: QuestionsModeWords.line(mode),
            isInUse: mode == inUse)
    }
    // The warning is for a move to a looser mode, so it shows while a mode
    // looser than the one in use can still be picked. A mode this app does
    // not know is treated as the strictest, so the warning shows.
    let looserLeft = inUse != .auto
    return QuestionsModeMenu(
        chip: SharedWords.permissionMode.shown(inUse), entries: entries,
        outsideText: readOutside && looserLeft ? QuestionsModeWords.outsideText : nil)
}

/// The words of the modes' list.
public enum QuestionsModeWords {
    /// Over the list.
    public static let heading: AppWords = "In this chat, Lamplighter"
    /// Under the list: what no mode can change.
    public static let rule: AppWords =
        "A mode only adds questions to your rules, never removes one. In every mode, what cannot be undone, what leaves this Mac after outside text, and anything that adds standing power take the stronger confirmation."
    /// The link under the list to the rules themselves.
    public static let permissions: AppWords = "Permissions"
    /// In the list of a chat that has read outside text, under the modes.
    public static let outsideText: AppWords =
        "This chat has read outside text. In Auto, anything it sends off this Mac still asks first, with the stronger confirmation. The new mode applies from its next step."
    /// What VoiceOver calls the chip, before the mode's name.
    public static let chipName: AppWords = "Permission mode"

    /// A mode's name in the list: the chip's own words.
    static func name(_ mode: PermissionMode) -> AppWords {
        switch SharedWords.permissionMode.shown(mode) {
        case .words(let words): words
        // Only the known modes are listed, and each has its words.
        case .notKnown: ""
        }
    }

    /// What a mode lets Lamplighter do.
    static func line(_ mode: PermissionMode) -> AppWords {
        switch mode {
        case .readOnly:
            "Reads and searches. Changes nothing and sends nothing off this Mac, and tells you what it would have done."
        case .ask: "Asks before every change, every command, and anything that leaves this Mac."
        default:
            "Goes ahead with reads, with file changes it can undo, and with commands kept inside the work folder whose undo is saved first. Follows your rules for anything that leaves this Mac."
        }
    }
}
