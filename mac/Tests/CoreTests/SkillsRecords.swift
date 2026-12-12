// Made-up records for the tests of the skills and improvement pages: a
// skill, and a suggested skill named release-notes.

import Foundation
import LinkRecords
import Words

@testable import Core

/// The owner's zone in these tests: London, where December is on UTC.
let skillsLondon = DrawingZone(ownerZone: "Europe/London")

/// A moment in UTC, written as the service writes one.
func skillsAt(_ text: String) -> Date {
    ISO8601DateFormatter().date(from: text) ?? .distantPast
}

/// Wednesday 9 December 2026, 10:00: "now" in these tests.
let skillsNow = skillsAt("2026-12-09T10:00:00Z")

/// Text as the model wrote it.
func modelText(_ text: String, unseen: [Unseen] = [], cut: Bool = false) -> MarkedText {
    MarkedText(text: text, source: .model, unseen: unseen, cut: cut)
}

/// A skill, in use unless said otherwise.
func madeUpSkill(
    _ name: String, author: SkillAuthor = .lamplighter, state: SkillState = .inUse,
    candidate: String? = nil, readOutside: Bool = false, notMeasured: Bool = false,
    problem: String? = nil, loaded: Int? = nil
) -> Skill {
    Skill(
        name: SkillName(rawValue: name), description: modelText("How to do one made-up thing."),
        author: author, state: state, notMeasured: notMeasured, readOutside: readOutside,
        candidate: candidate.map { ConfigId(rawValue: $0) },
        inUseSince: Time(skillsAt("2026-11-23T09:00:00Z")), loaded: loaded,
        problem: problem.map { modelText($0) }, skillRev: Rev(rawValue: "rev-\(name)"))
}

/// A suggested skill named release-notes, at a stage.
func madeUpCandidate(
    _ id: String = "cfg-release-notes", stage: CandidateStage = .share,
    readOutside: Bool = true, proposedBy: String = "model", promoteAfter: Date? = nil,
    surface: Surface = .skill, since: Date = skillsAt("2026-12-08T16:40:00Z")
) -> Candidate {
    Candidate(
        id: ConfigId(rawValue: id), parent: ConfigId(rawValue: "cfg-in-use"), surface: surface,
        target: "release-notes", stage: stage, stageSince: Time(since), proposedBy: proposedBy,
        reason: modelText("release-watch named an older release 3 times."),
        readOutside: readOutside, notMeasured: false, cases: [RunId(rawValue: "run-1")],
        sharePermille: stage == .share ? 200 : nil, promoteAfter: promoteAfter.map(Time.init),
        canWait: !readOutside, candidateRev: Rev(rawValue: "rev-\(id)-\(stage.rawValue)"))
}

/// The store's entry for a promotion that waits for the owner.
func candidateReadyEntry(_ id: String = "cfg-release-notes") -> AttentionEntry {
    AttentionEntry(
        id: "attention-\(id)", kind: .candidateReady, since: Time(skillsNow),
        line: modelText("A change waits for you."), candidate: ConfigId(rawValue: id))
}
