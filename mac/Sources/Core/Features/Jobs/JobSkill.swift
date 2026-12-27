// The skill a job works by, as its page, its card and its form show it, and the
// chat it was set up in.

import LinkRecords
import Words

/// The skill a job works by, whose name opens its page.
public struct JobSkill: Sendable, Equatable {
    /// Its name, in words.
    public let name: RecordText
    /// Its page.
    public let opens: Route
}

/// The chat a job was set up in, whose name opens it.
public struct JobSetUpIn: Sendable, Equatable {
    /// The chat's name, as the side menu shows it.
    public let name: SideChatName
    /// The chat.
    public let opens: Route
}

func jobSkill(_ job: Job) -> JobSkill? {
    job.skill.map { JobSkill(name: skillName($0), opens: .skill($0)) }
}

/// Nil for a job the owner wrote, and for a chat this app has not read, such as
/// one deleted since: a name that opens nothing helps nobody.
func jobSetUpIn(_ job: Job, sessions: [SessionId: Session]) -> JobSetUpIn? {
    guard let chat = job.fromChat, let session = sessions[chat] else { return nil }
    return JobSetUpIn(name: chatName(session), opens: .chat(chat))
}

/// The line of a job's card that names its skill, or says that it has none.
func jobsCardSkill(_ job: Job) -> JobsLine {
    guard let skill = jobSkill(job) else { return JobsLine("None") }
    return JobsLine([.record(skill.name)])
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
