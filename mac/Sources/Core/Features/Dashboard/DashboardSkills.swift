// The dashboard's view of the skills: those the owner may want to change,
// each with the one reason, then those used last. It gives no counts and says
// nothing of how good a skill is, since nothing here has judged that.

import Foundation
import LinkRecords
import Words

/// What the view draws.
public struct DashboardSkills: Sendable, Equatable {
    /// The skills to check.
    public let toCheck: [DashboardSkill]
    /// The skills used last, the newest first.
    public let lately: [DashboardUse]
}

/// A skill to check.
public struct DashboardSkill: Sendable, Equatable, Identifiable {
    /// The skill, whose page its button opens.
    public let id: SkillName
    /// Its name, in words.
    public let name: RecordText
    /// Why it is there.
    public let why: AppWords
}

/// A thing a run used: what, where and when.
public struct DashboardUse: Sendable, Equatable, Identifiable {
    /// The skill's name or the fact's id.
    public let id: String
    /// What it is, as its row says it.
    public let what: DashboardThing
    /// The page of the thing.
    public let opens: Route
    /// The chat or job it was used in. Nil for one this app has not read.
    public let chat: SideChatName?
    /// That chat.
    public let session: SessionId
    /// "Today", "Tuesday", "November 23".
    public let day: AppWords
}

/// What a run used.
public enum DashboardThing: Sendable, Equatable {
    /// A skill, by its name in words.
    case skill(RecordText)
    /// A fact, by its own words.
    case fact(MarkedText)
}

/// How many runs must have loaded a skill before the page says that only the
/// owner ever asks for it: fewer show nothing.
private let enoughRuns = 3
/// How long a skill rests before the page asks about it, in days.
private let restingDays = 30.0
/// The most rows under "Used lately".
private let mostLately = 5

/// The view from the list of skills and the store's chats.
public func dashboardSkills(
    _ read: ReadState<SkillListReturns>, sessions: [SessionId: Session], now: Date,
    zone: DrawingZone
) -> SkillsRead<DashboardSkills> {
    skillsRead(read) { answer in
        let inUse = answer.skills.filter { $0.state == .inUse }
        let used = inUse.compactMap { skill in skill.lastUsed.map { (skill, $0) } }
            .sorted { $0.1.at.date > $1.1.at.date }
        return DashboardSkills(
            // One the owner turned off rests because they said so.
            toCheck: inUse.filter(\.on).compactMap { skill in
                whyToCheck(skill, now: now).map {
                    DashboardSkill(id: skill.name, name: skillName(skill.name), why: $0)
                }
            },
            lately: used.prefix(mostLately).map { skill, use in
                DashboardUse(
                    id: skill.name.rawValue, what: .skill(skillName(skill.name)),
                    opens: .skill(skill.name), chat: sessions[use.session].map(chatName),
                    session: use.session, day: skillUsedOn(use.at.date, now: now, in: zone))
            })
    }
}

/// The one reason to look at a skill, or nil. A skill the service doesn't
/// count, or one in use for less than a month, gives none.
private func whyToCheck(_ skill: Skill, now: Date) -> AppWords? {
    guard let loaded = skill.loaded else { return nil }
    if loaded >= enoughRuns, skill.asked == loaded { return DashboardWords.onlyByName }
    guard let since = skill.lastUsed?.at ?? skill.inUseSince else { return nil }
    let rests = now.timeIntervalSince(since.date) > restingDays * 24 * 3600
    return rests ? DashboardWords.notUsedInAMonth : nil
}
