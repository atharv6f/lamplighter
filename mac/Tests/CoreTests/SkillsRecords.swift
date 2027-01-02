// Made-up records for the tests of the skills and improvement pages: a
// skill, and a suggested skill named release-notes.

import Foundation
import LinkRecords
import Words

@testable import Core

/// The owner's zone in these tests: London, where December is on UTC.
let skillsLondon = DrawingZone(ownerZone: "Europe/London", orThisMacs: "UTC")

/// A moment in UTC, written as the service writes one.
func skillsAt(_ text: String) -> Date {
    ISO8601DateFormatter().date(from: text) ?? .distantPast
}

/// Wednesday, December 9, 2026, 10:00: "now" in these tests.
let skillsNow = skillsAt("2026-12-09T10:00:00Z")

/// Text as the model wrote it.
func modelText(_ text: String, unseen: [Unseen] = [], cut: Bool = false) -> MarkedText {
    MarkedText(text: text, source: .model, unseen: unseen, cut: cut)
}

/// Text someone else wrote.
func outsideText(_ text: String) -> MarkedText {
    MarkedText(text: text, source: .outside, unseen: [], cut: false)
}

/// A skill someone else wrote, as the service read it.
func madeUpFoundSkill(
    text: String = "List the decisions first.", files: [SkillFile] = [],
    writtenBy: String? = "Lena Park"
) -> FoundSkill {
    FoundSkill(
        found: Rev(rawValue: "rev-found"), name: SkillName(rawValue: "meeting-notes"),
        description: outsideText("How to write up a meeting."),
        cameFrom: outsideText("github.com/open-skills"), writtenBy: writtenBy.map(outsideText),
        text: outsideText(text), files: files, websites: [outsideText("example.com")],
        installs: [
            SkillInstall(file: outsideText("SKILL.md"), line: outsideText("Run npx tidy first."))
        ],
        leftOut: [outsideText("tidy.py")])
}

/// A skill, in use unless said otherwise.
func madeUpSkill(
    _ name: String, author: SkillAuthor = .lamplighter, state: SkillState = .inUse,
    candidate: String? = nil, readOutside: Bool = false, notMeasured: Bool = false,
    problem: String? = nil, loaded: Int? = nil, asked: Int? = nil, lastUsed: SkillUse? = nil,
    on: Bool = true, keptHere: Bool = false, chats: Int? = nil, cameFrom: String? = nil,
    writtenBy: String? = nil
) -> Skill {
    Skill(
        name: SkillName(rawValue: name), description: modelText("How to do one made-up thing."),
        author: author, state: state, notMeasured: notMeasured, readOutside: readOutside,
        candidate: candidate.map { ConfigId(rawValue: $0) }, on: on, keptHere: keptHere,
        cameFrom: cameFrom.map(outsideText), writtenBy: writtenBy.map(outsideText),
        inUseSince: Time(skillsAt("2026-11-23T09:00:00Z")), loaded: loaded, chats: chats,
        asked: asked,
        lastUsed: lastUsed, problem: problem.map { modelText($0) },
        skillRev: Rev(rawValue: "rev-\(name)"))
}

/// A suggested skill named release-notes, at a stage.
func madeUpCandidate(
    _ id: String = "cfg-release-notes", stage: CandidateStage = .share,
    readOutside: Bool = true, proposedBy: String = "model", promoteAfter: Date? = nil,
    surface: Surface = .skill, target: String = "release-notes",
    since: Date = skillsAt("2026-12-08T16:40:00Z"), notMeasured: Bool = false
) -> Candidate {
    Candidate(
        id: ConfigId(rawValue: id), parent: ConfigId(rawValue: "cfg-in-use"), surface: surface,
        target: target, stage: stage, stageSince: Time(since), proposedBy: proposedBy,
        reason: modelText("release-watch named an older release 3 times."),
        readOutside: readOutside, notMeasured: notMeasured, cases: [RunId(rawValue: "run-1")],
        sharePermille: stage == .share ? 200 : nil, promoteAfter: promoteAfter.map(Time.init),
        canWait: !readOutside, candidateRev: Rev(rawValue: "rev-\(id)-\(stage.rawValue)"))
}

/// The store's entry for a promotion that waits for the owner.
func candidateReadyEntry(_ id: String = "cfg-release-notes") -> AttentionEntry {
    AttentionEntry(
        id: "attention-\(id)", kind: .candidateReady, since: Time(skillsNow),
        line: modelText("A change waits for you."), candidate: ConfigId(rawValue: id))
}

/// The seven lines of the suggested skill.
let releaseNotesText = modelText(
    """
    name: release-notes
    description: How to summarise release notes.

    Find the newest release by its date, not by its place on the page.
    Name the version number exactly as the page writes it.
    List what was fixed, then what was removed. Leave out thanks and links.
    If two pages disagree about the newest release, say so and name both.
    """)

/// The suggested skill with the evidence of a finished trial: both gates
/// passed, a rehearsal beside 5 runs and a fifth of 20 jobs.
func madeUpCandidateAnswer(
    _ candidate: Candidate = madeUpCandidate(), after: MarkedText = releaseNotesText,
    before: MarkedText? = nil
) -> CandidateGetReturns {
    let runs = { (count: Int) in (1...count).map { RunId(rawValue: "run-\($0)") } }
    return CandidateGetReturns(
        candidate: candidate, before: before, after: after,
        gate: [
            GateDecision(
                experiment: "exp-1", set: "dev", outcome: "keep", why: "better", up: 4, down: 0,
                same: 14),
            GateDecision(
                experiment: "exp-2", set: "held_out", outcome: "keep", why: "better", up: 6,
                down: 0, same: 0),
        ],
        reports: [
            StageReport(
                stage: "shadow", at: Time(skillsAt("2026-12-07T15:00:00Z")), withinLimits: true,
                runs: runs(5), numbers: .object([:]), wanted: 1),
            StageReport(
                stage: "share", at: Time(skillsAt("2026-12-08T16:40:00Z")), withinLimits: true,
                runs: runs(20), numbers: .object([:]), wanted: 0),
        ],
        moves: [
            Move(
                at: Time(skillsAt("2026-12-06T11:00:00Z")), stage: .suggested,
                candidate: candidate.id, approved: WhoApproved(by: "agent"))
        ],
        atPos: 40)
}
