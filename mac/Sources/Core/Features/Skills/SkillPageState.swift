// The page of one skill: its name, how many chats used it, who wrote it when
// it was someone else and what it can reach then, and its text as the version
// in use holds it. Once the owner has saved an edit, the page says so and
// marks the lines that changed against the earlier text, with a way back to
// it. The texts it had before are on a page of their own.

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
    /// The skill.
    public let id: SkillName
    /// Its name, in words.
    public let name: RecordText
    /// Its one line, which an edit starts from.
    public let description: MarkedText
    /// How many chats used it. Nil when the service does not count it.
    public let used: AppWords?
    /// Whether it is on. One turned off is kept, and nothing uses it.
    public let on: Bool
    /// Whether only models on this Mac may read it, as a chat there wrote it.
    public let keptHere: Bool
    /// For a skill someone else wrote: where it came from and what it can
    /// reach. Nil for the owner's own and for Lamplighter's.
    public let outside: SkillFromOutside?
    /// Its text whole, which an edit starts from.
    public let text: MarkedText
    /// Its text, line by line. After a save, each line is marked against the
    /// earlier text, and the lines taken out are among them.
    public let lines: [SkillsLine]
    /// Its other texts, which its instructions can name.
    public let files: [SkillFile]
    /// Who wrote the text in use.
    public let author: SkillAuthor
    /// Since when it is in use. Nil when the service does not know.
    public let inUseSince: Time?
    /// The ask in a chat that made it, when one did.
    public let fromChat: SkillFromChat?
    /// The texts it had before, newest first.
    public let versions: [SkillVersion]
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
/// when the page has not saved. The save is said, and the earlier text offered
/// back, only while the answer holds the text the save made: an answer from
/// before it names another earlier text, and one from after a later change
/// marks lines against the wrong one.
public func skillPageState(
    _ read: ReadState<SkillGetReturns>, saved: SkillSaved?, zone: DrawingZone
) -> SkillPageState {
    SkillPageState(
        skill: skillsRead(read) { answer in
            let savedAt = saved.flatMap { $0.skillRev == answer.skill.skillRev ? $0.at : nil }
            let earlier = answer.versions.first
            return SkillShown(
                id: answer.skill.name,
                name: skillName(answer.skill.name),
                description: answer.skill.description,
                used: skillUsed(answer.skill),
                on: answer.skill.on,
                keptHere: answer.skill.keptHere,
                outside: SkillFromOutside(answer),
                text: answer.text,
                lines: skillPageLines(answer.text, earlier: savedAt == nil ? nil : earlier?.text),
                files: answer.files,
                author: answer.skill.author,
                inUseSince: answer.skill.inUseSince,
                fromChat: answer.fromChat,
                versions: answer.versions,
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

/// "Used in 3 chats". A skill that only jobs used says so, since its count of
/// chats alone would read as one nothing used.
private func skillUsed(_ skill: Skill) -> AppWords? {
    guard let loaded = skill.loaded, let chats = skill.chats else { return nil }
    if loaded == 0 { return SkillsWords.neverUsed }
    return chats == 0 ? SkillsWords.usedByJobs : SkillsWords.usedIn(chats: chats)
}

/// The day alone in its row: "Today", "Tuesday", "November 23".
func skillUsedOn(_ day: Date, now: Date, in zone: DrawingZone) -> AppWords {
    let words = skillsDay(day, now: now, in: zone)
    return words == "today" ? "Today" : words
}

/// "Saved at 2:20 PM. In use from the next run, and a run that is open keeps
/// the old text. The line you changed is below."
private func skillSavedWords(at saved: Date, hasEarlier: Bool, zone: DrawingZone) -> AppWords {
    let head: AppWords =
        "Saved at " + clockTime(saved, in: zone)
        + ". In use from the next run, and a run that is open keeps the old text."
    return hasEarlier ? head + " What you changed is marked below." : head
}
