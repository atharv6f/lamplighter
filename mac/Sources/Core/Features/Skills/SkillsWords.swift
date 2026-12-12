// The skills and improvement area's own words: the words of its values and of its states
// that the shared wording does not have. A value the app does not know is shown as its
// own text in mono, as every table does.

import LinkRecords
import Words

/// The skills and improvement area's words.
public enum SkillsWords {
    /// The page "Skills", and the way back to it.
    public static let skills: AppWords = "Skills"
    /// What the page "Skills" says under its title.
    public static let skillsLead: AppWords =
        "Short instructions Lamplighter follows for one kind of task. It picks one up by itself when a task fits. To ask for one by name, type / in any chat."
    /// The page "Improvement", and the row that opens it.
    public static let improvement: AppWords = "Improvement"
    /// The line of the row that opens "Improvement".
    public static let improvementRow: AppWords =
        "Every change Lamplighter has made to itself, the evidence for each, and going back"
    /// A promotion that waits for the owner, beside its dot.
    public static let waitsForYou: AppWords = "Waits for you"

    /// Who wrote a skill, as the right of its row on "Skills" says it.
    public static let author = WordTable<SkillAuthor>([
        .you: "Yours",
        .lamplighter: "By Lamplighter",
    ])

    /// Where a skill stands, as the right of its row says it when it is not
    /// simply in use.
    public static let skillState = WordTable<SkillState>([
        .inUse: "In use",
        .suggested: "Suggested",
        .onTrial: "Being tried",
        .waiting: "Waits for you",
        .leftOut: "Left out",
    ])
}
