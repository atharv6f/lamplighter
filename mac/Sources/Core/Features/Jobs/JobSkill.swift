// The skill a job works by, as its card and its form show it, and the chat it
// was set up in.

import LinkRecords
import Words

/// The chat the job was set up in. Nil for a job the owner wrote, and for a chat
/// this app has not read, such as one deleted since.
func jobSetUpIn(_ job: Job, sessions: [SessionId: Session]) -> Route? {
    job.fromChat.flatMap { sessions[$0] == nil ? nil : .chat($0) }
}

/// The line of a job's card that names its skill, or says that it has none.
func jobsCardSkill(_ job: Job) -> JobsLine {
    guard let skill = job.skill else { return JobsLine("None") }
    return JobsLine([.record(skillName(skill))])
}

/// One skill a job's form offers.
public struct JobsSkillChoice: Sendable, Equatable, Identifiable {
    /// The skill's name as the form sends it: an empty text for none.
    public let id: String
    /// What the list says.
    public let words: JobsLine
}

/// The skills a job's form offers: none, then each one in use and not turned
/// off, in the service's order. The one the job holds is among them also when
/// it is not in use any more, and says so, so that it can be seen and changed.
/// Empty when there is nothing to pick.
public func jobsSkillChoices(
    _ skills: ReadState<SkillListReturns>, holding held: String
) -> [JobsSkillChoice] {
    guard case .loaded(let list) = skills else { return [] }
    var choices = list.skills.filter { $0.state == .inUse && $0.on }.map {
        JobsSkillChoice(id: $0.name.rawValue, words: JobsLine([.record(skillName($0.name))]))
    }
    if !held.isEmpty, !choices.contains(where: { $0.id == held }) {
        let name = JobsLine([.record(skillName(SkillName(rawValue: held)))])
        choices.append(JobsSkillChoice(id: held, words: name + ", not in use"))
    }
    guard !choices.isEmpty else { return [] }
    return [JobsSkillChoice(id: "", words: JobsLine("None"))] + choices
}
