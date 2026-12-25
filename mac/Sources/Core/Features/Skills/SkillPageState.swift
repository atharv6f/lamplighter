// The page of one skill: its name and one line, where it was used last, who
// wrote it, and its text as the version in use holds it. Once the owner has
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
    /// The skill.
    public let id: SkillName
    /// Its name, in words.
    public let name: RecordText
    /// Its one line.
    public let description: MarkedText
    /// Its text, line by line. After a save, each line is marked against the
    /// earlier text, and the lines taken out are among them.
    public let lines: [SkillsLine]
    /// Where it was used last. Nil when the service does not count it.
    public let lastUse: SkillLastUse?
    /// Who wrote it.
    public let writtenBy: ShownValue
    /// Whether it was put in use without a trial.
    public let notTried: Bool
    /// Since when its text is what it is now, when the service says so.
    public let changed: AppWords?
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

/// Where a skill was used last.
public enum SkillLastUse: Sendable, Equatable {
    /// No run has loaded it.
    case never
    /// The day, and the chat or job it was used in, whose name opens it. A
    /// chat this app has not read is left out.
    case used(AppWords, in: SideChatName?, opens: Route)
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

/// The page from its read and the store's chats. `saved` is the owner's save of
/// this page, or nil when the page has not saved. The save is said, and the
/// earlier text offered back, only while the answer holds the text the save
/// made: an answer from before it names another earlier text, and one from
/// after a later change marks lines against the wrong one.
public func skillPageState(
    _ read: ReadState<SkillGetReturns>, saved: SkillSaved?, sessions: [SessionId: Session],
    now: Date, zone: DrawingZone
) -> SkillPageState {
    SkillPageState(
        skill: skillsRead(read) { answer in
            let savedAt = saved.flatMap { $0.skillRev == answer.skill.skillRev ? $0.at : nil }
            let earlier = answer.versions.first
            return SkillShown(
                id: answer.skill.name,
                name: skillName(answer.skill.name),
                description: answer.skill.description,
                lines: skillPageLines(answer.text, earlier: savedAt == nil ? nil : earlier?.text),
                lastUse: skillLastUse(answer.skill, sessions: sessions, now: now, zone: zone),
                writtenBy: SkillsWords.writtenBy.shown(answer.skill.author),
                notTried: answer.skill.notMeasured,
                changed: skillChanged(answer, zone: zone),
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

func skillLastUse(
    _ skill: Skill, sessions: [SessionId: Session], now: Date, zone: DrawingZone
) -> SkillLastUse? {
    guard skill.loaded != nil else { return nil }
    guard let use = skill.lastUsed else { return .never }
    return .used(
        skillUsedOn(use.at.date, now: now, in: zone), in: sessions[use.session].map(chatName),
        opens: .chat(use.session))
}

/// The day alone in its row: "Today", "Tuesday", "November 23".
func skillUsedOn(_ day: Date, now: Date, in zone: DrawingZone) -> AppWords {
    let words = skillsDay(day, now: now, in: zone)
    return words == "today" ? "Today" : words
}

/// "Changed November 23", or "Added" for a skill whose text is its first.
private func skillChanged(_ answer: SkillGetReturns, zone: DrawingZone) -> AppWords? {
    answer.skill.inUseSince.map { since in
        (answer.versions.isEmpty ? "Added " : "Changed ") + dayAndWholeMonth(since.date, in: zone)
    }
}

/// "Saved at 2:20 PM. In use from the next run, and a run that is open keeps
/// the old text. The line you changed is below."
private func skillSavedWords(at saved: Date, hasEarlier: Bool, zone: DrawingZone) -> AppWords {
    let head: AppWords =
        "Saved at " + clockTime(saved, in: zone)
        + ". In use from the next run, and a run that is open keeps the old text."
    return hasEarlier ? head + " What you changed is marked below." : head
}
