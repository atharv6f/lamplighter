// The page "Skills": a tile for each skill that works, and above them a card
// for each one that waits for the owner: a suggestion to look at, a trial that
// is done, or a skill that is left out with the reason.

import LinkRecords
import Words

/// What the page "Skills" draws.
public struct SkillsListState: Sendable, Equatable {
    /// The skills, or why they are not shown yet.
    public let skills: SkillsRead<SkillsShelf>

    /// What the page says in place of tiles once the service answered with
    /// no skill: an empty page alone reads as one that did not load.
    public var noSkills: AppWords? {
        if case .shown(let shelf) = skills, shelf.isEmpty { SkillsWords.noSkills } else { nil }
    }
}

/// The skills as the page lays them out.
public struct SkillsShelf: Sendable, Equatable {
    /// Those that wait for the owner, in the service's order.
    public let cards: [SkillsCard]
    /// The rest, in the service's order.
    public let tiles: [SkillsTile]

    /// Whether there is no skill at all.
    public var isEmpty: Bool { cards.isEmpty && tiles.isEmpty }
}

/// A skill that waits for the owner.
public struct SkillsCard: Sendable, Equatable, Identifiable {
    /// The skill.
    public let id: SkillName
    /// Its name, in words.
    public let name: RecordText
    /// Why it waits.
    public let why: ShownValue
    /// Whether text from outside may have shaped it.
    public let readOutside: Bool
    /// What it does, or for a skill left out, the service's reason.
    public let detail: MarkedText
    /// The suggestion its button opens. A skill left out has none: it is
    /// mended in the owner's folder, and has no page while it isn't in use.
    public let opens: Route?
}

/// One skill's tile.
public struct SkillsTile: Sendable, Equatable, Identifiable {
    /// The skill.
    public let id: SkillName
    /// Its name, in words.
    public let name: RecordText
    /// What it does: its one line, as the model sees it.
    public let description: MarkedText
    /// Where it stands, when it isn't simply in use: "Being tried", or "Off"
    /// for one the owner turned off.
    public let standing: ShownValue?
    /// The page the tile opens.
    public let opens: Route
}

/// The page from its two reads.
public func skillsListState(
    skills: ReadState<SkillListReturns>, candidates: ReadState<CandidateListReturns>
) -> SkillsListState {
    SkillsListState(
        skills: skillsRead(skills, candidates) { skills, candidates in
            let readOutside = Set(candidates.candidates.filter(\.readOutside).map(\.id))
            return SkillsShelf(
                cards: skills.skills.filter(skillWaits).map { skill in
                    skillsCard(
                        skill,
                        readOutside: skill.readOutside
                            || skill.candidate.map(readOutside.contains) == true)
                },
                tiles: skills.skills.filter { !skillWaits($0) }.map(skillsTile))
        })
}

/// A skill's name as a person says it: "Invoice names" for `invoice-names`.
public func skillName(_ name: SkillName) -> RecordText {
    RecordText(ToolNames.readable(name.rawValue))
}

private func skillWaits(_ skill: Skill) -> Bool {
    [.suggested, .waiting, .leftOut].contains(skill.state)
}

private func skillsTile(_ skill: Skill) -> SkillsTile {
    let candidate = skill.state == .onTrial ? skill.candidate : nil
    return SkillsTile(
        id: skill.name, name: skillName(skill.name), description: skill.description,
        standing: skillsStanding(skill),
        opens: candidate.map { .candidate($0) } ?? .skill(skill.name))
}

private func skillsStanding(_ skill: Skill) -> ShownValue? {
    if skill.state != .inUse { return SkillsWords.skillState.shown(skill.state) }
    return skill.on ? nil : .words(SkillsWords.off)
}

/// A skill left out has no suggestion to open, and says the service's reason.
private func skillsCard(_ skill: Skill, readOutside: Bool) -> SkillsCard {
    SkillsCard(
        id: skill.name, name: skillName(skill.name),
        why: SkillsWords.skillState.shown(skill.state), readOutside: readOutside,
        detail: skill.state == .leftOut ? skill.problem ?? skill.description : skill.description,
        opens: skill.candidate.map { .candidate($0) })
}
