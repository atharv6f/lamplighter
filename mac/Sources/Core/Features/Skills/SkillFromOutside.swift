// A skill someone else wrote: where it came from, and what it can reach. The
// owner sees it before the skill is added, and on the skill's page after.

import LinkRecords

/// Where a skill from someone else came from, and what it can reach.
public struct SkillFromOutside: Sendable, Equatable {
    /// The link or the file it was read from.
    public let cameFrom: MarkedText
    /// The author its own text names. Nothing has checked it.
    public let writtenBy: MarkedText?
    /// The one line every chat is given about it, used or not.
    public let toldEveryChat: MarkedText
    /// The sites its texts name.
    public let websites: [MarkedText]
    /// Its lines that have something installed. They are known only while it
    /// is being added, for the owner to decide by.
    public let installs: [SkillInstall]
    /// The files that came with it and are not added. They are known only
    /// while it is being added.
    public let leftOut: [MarkedText]

    /// A skill that was read and not added yet.
    init(_ found: FoundSkill) {
        cameFrom = found.cameFrom
        writtenBy = found.writtenBy
        toldEveryChat = found.description
        websites = found.websites
        installs = found.installs
        leftOut = found.leftOut
    }

    /// A skill in use, or nil when nobody else wrote it.
    init?(_ answer: SkillGetReturns) {
        guard answer.skill.author == .someoneElse, let from = answer.skill.cameFrom else {
            return nil
        }
        cameFrom = from
        writtenBy = answer.skill.writtenBy
        toldEveryChat = answer.skill.description
        websites = answer.websites
        installs = []
        leftOut = []
    }
}
