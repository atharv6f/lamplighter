// The page "Skills": every skill, with what stands at the right of its row,
// a line for one that is being tried, and the reason for one that is left
// out. A row opens the skill, or the suggestion it is part of.

import LinkRecords
import Words

/// What the page "Skills" draws.
public struct SkillsListState: Sendable, Equatable {
    /// The skills, or why they are not shown yet.
    public let skills: SkillsRead<[SkillsRow]>

    /// What the page says in place of rows once the service answered with
    /// no skill: an empty list alone reads as a page that did not load.
    public var noSkills: AppWords? {
        if case .shown(let rows) = skills, rows.isEmpty { SkillsWords.noSkills } else { nil }
    }
}

/// One skill's row.
public struct SkillsRow: Sendable, Equatable {
    /// Its name.
    public let name: RecordText
    /// Its one line, as the model sees it.
    public let description: MarkedText
    /// For a skill that is suggested or being tried, where its trial stands.
    public let stage: AppWords?
    /// For a skill that is left out, the service's reason.
    public let problem: MarkedText?
    /// What stands at the right of the row.
    public let tag: SkillsRowTag
    /// The page the row opens.
    public let opens: Route
}

/// What stands at the right of a skill's row.
public enum SkillsRowTag: Sendable, Equatable {
    /// A promotion waits for the owner: the dot of what needs the owner, and
    /// its words.
    case waitsForYou
    /// A quiet word: who wrote it, or where it stands.
    case said(ShownValue)
}

/// The page from its two reads. A skill that is left out comes first, so its
/// reason is seen; the rest keep the service's order, suggested and waiting
/// ones first.
public func skillsListState(
    skills: ReadState<SkillListReturns>, candidates: ReadState<CandidateListReturns>
) -> SkillsListState {
    SkillsListState(
        skills: skillsRead(skills, candidates) { skills, candidates in
            let stages = Dictionary(
                candidates.candidates.map { ($0.id, $0) }, uniquingKeysWith: { first, _ in first })
            let rows = skills.skills.map { skill in
                skillsRow(skill, candidate: skill.candidate.flatMap { stages[$0] })
            }
            return rows.filter { $0.problem != nil } + rows.filter { $0.problem == nil }
        })
}

/// One skill's row, with the candidate it is part of when it is one.
func skillsRow(_ skill: Skill, candidate: Candidate?) -> SkillsRow {
    let beingTried: Set<SkillState> = [.suggested, .onTrial, .waiting]
    let opens: Route =
        if let id = skill.candidate, beingTried.contains(skill.state) {
            .candidate(id)
        } else {
            .skill(skill.name)
        }
    return SkillsRow(
        name: RecordText(skill.name.rawValue),
        description: skill.description,
        stage: beingTried.contains(skill.state) ? skillsStage(skill, candidate: candidate) : nil,
        problem: skill.state == .leftOut ? skill.problem : nil,
        tag: skillsTag(skill),
        opens: opens)
}

/// What stands at the right of a skill's row.
private func skillsTag(_ skill: Skill) -> SkillsRowTag {
    switch skill.state {
    case .waiting: .waitsForYou
    case .inUse where skill.notMeasured: .said(.words("Not measured"))
    case .inUse: .said(SkillsWords.author.shown(skill.author))
    default: .said(SkillsWords.skillState.shown(skill.state))
    }
}

/// Where a skill's trial stands, after its description, and whether it was
/// written after its chat read text from outside, which the owner should
/// know before trusting it.
private func skillsStage(_ skill: Skill, candidate: Candidate?) -> AppWords {
    let stage: AppWords =
        switch (skill.state, candidate?.stage) {
        case (.waiting, _):
            "Being tried: its trial is done, and it waits for your promotion in Activity."
        case (.suggested, _): "Suggested: its trial has not started."
        case (_, .gatePassed?): "Being tried: it passed the gate."
        case (_, .shadow?): "Being tried: in a rehearsal beside real runs."
        case (_, .share?): "Being tried: on a share of real jobs."
        default: "Being tried."
        }
    let outside: AppWords =
        skill.readOutside || candidate?.readOutside == true
        ? " It was written after its chat read text from outside." : ""
    return stage + outside
}
