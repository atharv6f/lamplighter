// A skill that only models on this Mac may read, as a chat there wrote it.
// The owner lets every model read it on its page, or by sending it with a
// message to a paid model, which the page says before they press.

import LinkRecords

extension ReadLoader {
    /// The skill, when a message to this model would be the first to take it
    /// off this Mac. Nil with a model on this Mac.
    public func goesOut(_ skill: SkillName?, to paid: PaidModel?) -> SkillName? {
        guard let skill, paid != nil,
            let skills = state(Calls.skillList, SkillListParams()).answer?.skills,
            skills.contains(where: { $0.name == skill && $0.keptHere })
        else { return nil }
        return skill
    }

    /// Asks again which skills stay on this Mac, after the service said that
    /// the one picked does and took nothing.
    func askAgain(of skill: SkillName?) async {
        guard skill != nil else { return }
        await tryAgain(Calls.skillList, SkillListParams())
    }
}

extension ActRunner {
    /// Lets every model read the skill the page told of, before the message
    /// that takes it along. When that fails the message still goes, and the
    /// service refuses it with the reason.
    func letOut(_ skill: SkillName?) async {
        guard let skill else { return }
        await control(for: Calls.skillLetOut).press(SkillLetOutParams(name: skill))
    }
}
