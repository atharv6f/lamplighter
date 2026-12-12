// The page of one skill: its name and one line, its text as the version in
// use holds it, who wrote it and since when it is in use. Once the owner has
// saved an edit, the page says so and marks the lines that changed against
// the earlier text, with a way back to it.

import Foundation
import LinkRecords
import Words

/// What a skill's page draws.
public struct SkillPageState: Sendable, Equatable {
    /// The skill, or why it is not shown yet.
    public let skill: SkillsRead<SkillShown>
}

/// A skill as its page shows it.
public struct SkillShown: Sendable, Equatable {
    /// Its name.
    public let name: SkillName
    /// Its one line.
    public let description: MarkedText
    /// Its text, line by line. After a save, each line is marked against the
    /// earlier text, and the lines taken out are among them.
    public let lines: [SkillsLine]
    /// Who wrote it, since when it is in use, and how often it was loaded.
    public let note: AppWords
    /// Its text whole, which an edit starts from.
    public let text: MarkedText
    /// After a save: what the page says about it.
    public let saved: AppWords?
    /// The earlier text a press puts back, when there is one.
    public let goBackTo: Rev?
    /// The mark of the text as the page shows it, which an edit carries.
    public let skillRev: Rev
    /// Whether an edit may start from the text: not when only its start
    /// came, since saving would put the start in place of the whole.
    public let mayEdit: Bool
}

/// The owner's save of this page: when it was done, and the mark of the
/// text it saved.
public struct SkillSaved: Sendable, Equatable {
    /// When the save was done.
    public let at: Date
    /// The mark the save answered with.
    public let skillRev: Rev

    /// The save from its time and its mark.
    public init(at: Date, skillRev: Rev) {
        self.at = at
        self.skillRev = skillRev
    }
}

/// The page from its read. `saved` is the owner's save of this page, or nil
/// when the page has not saved. The save is said, and the earlier text
/// offered back, only while the answer holds the text the save made: an
/// answer from before it names another earlier text, and one from after a
/// later change marks lines against the wrong one.
public func skillPageState(
    _ read: ReadState<SkillGetReturns>, saved: SkillSaved?, zone: DrawingZone
) -> SkillPageState {
    SkillPageState(
        skill: skillsRead(read) { answer in
            let savedAt = saved.flatMap { $0.skillRev == answer.skill.skillRev ? $0.at : nil }
            let earlier = answer.versions.first
            return SkillShown(
                name: answer.skill.name,
                description: answer.skill.description,
                lines: skillPageLines(answer.text, earlier: savedAt == nil ? nil : earlier?.text),
                note: skillNote(answer.skill, zone: zone),
                text: answer.text,
                saved: savedAt.map {
                    skillSavedWords(at: $0, hasEarlier: earlier != nil, zone: zone)
                },
                goBackTo: savedAt == nil ? nil : earlier?.skillRev,
                skillRev: answer.skill.skillRev,
                mayEdit: !answer.text.cut)
        })
}

/// The text's lines: marked against the earlier text after a save, and all
/// the same otherwise.
private func skillPageLines(_ text: MarkedText, earlier: MarkedText?) -> [SkillsLine] {
    guard let earlier else {
        return skillsLines(of: text).map { SkillsLine(mark: .same, text: $0) }
    }
    return skillsChangedLines(from: earlier, to: text)
}

/// "Written by Lamplighter. In use since 23 November. Loaded in 6 runs."
func skillNote(_ skill: Skill, zone: DrawingZone) -> AppWords {
    var parts: [AppWords] = [
        skill.author == .you ? "Written by you." : "Written by Lamplighter."
    ]
    if let since = skill.inUseSince {
        parts.append("In use since " + skillsDate(since.date, in: zone) + ".")
    }
    if skill.notMeasured {
        parts.append("Not measured: it was put in use without a trial.")
    }
    if let loaded = skill.loaded {
        parts.append(
            loaded == 1 ? "Loaded in 1 run." : "Loaded in \(countWords(loaded)) runs.")
    }
    return AppWords.joined(parts, separator: " ")
}

/// "Saved at 14:20. In use from the next run, and a run that is open keeps
/// the old text. The line you changed is below."
private func skillSavedWords(at saved: Date, hasEarlier: Bool, zone: DrawingZone) -> AppWords {
    let head: AppWords =
        "Saved at " + clockTime(saved, in: zone)
        + ". In use from the next run, and a run that is open keeps the old text."
    return hasEarlier ? head + " What you changed is marked below." : head
}
