// The texts a skill has had, newest first, the one in use among them: when
// each was put in use, who wrote it, and for one that an ask in a chat made,
// what changed and which chat. And what going back to one would change.

import LinkRecords
import Words

/// One text of a skill, as its row shows it.
public struct SkillVersionRow: Sendable, Equatable, Identifiable {
    /// The text's mark.
    public let id: Rev
    /// When it was put in use. Nil when the service does not know.
    public let when: AppWords?
    /// Who wrote it.
    public let author: SkillAuthor
    /// What the ask in a chat changed, a line for each time it saved.
    public let changed: [MarkedText]
    /// The chat it was asked in. Nil for a text that came another way, and
    /// for a chat this app has not read, such as one deleted since.
    public let chat: SkillVersionChat?
    /// The text itself, to go back to. Nil for the one in use.
    public let earlier: SkillVersion?
}

/// A chat a row names and opens.
public struct SkillVersionChat: Sendable, Equatable {
    /// Its name.
    public let name: SideChatName
    /// Its page.
    public let opens: Route
}

/// The rows of a skill's texts.
public func skillVersionRows(
    _ skill: SkillShown, sessions: [SessionId: Session], zone: DrawingZone
) -> [SkillVersionRow] {
    let inUse = SkillVersionRow(
        id: skill.skillRev, when: skill.inUseSince.map { skillVersionTime($0, zone: zone) },
        author: skill.author, changed: skill.fromChat?.said ?? [],
        chat: chat(skill.fromChat, sessions), earlier: nil)
    return [inUse]
        + skill.versions.map { version in
            SkillVersionRow(
                id: version.skillRev, when: skillVersionTime(version.savedAt, zone: zone),
                author: version.author, changed: version.fromChat?.said ?? [],
                chat: chat(version.fromChat, sessions), earlier: version)
        }
}

private func chat(_ asked: SkillFromChat?, _ sessions: [SessionId: Session]) -> SkillVersionChat? {
    guard let asked, let session = sessions[asked.session] else { return nil }
    return SkillVersionChat(name: chatName(session), opens: .chat(asked.session))
}

/// When a text was put in use: "November 23 at 9:00 AM".
func skillVersionTime(_ time: Time, zone: DrawingZone) -> AppWords {
    dayAndWholeMonth(time.date, in: zone) + " at " + clockTime(time.date, in: zone)
}

/// The text in use with what going back would change in it: its lines that
/// would go marked removed, and those that would come back marked added.
public func skillVersionLines(_ version: SkillVersion, inUse: MarkedText) -> [SkillsLine] {
    skillsChangedLines(from: inUse, to: version.text)
}
