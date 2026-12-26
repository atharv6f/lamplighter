// The page of one suggested change, in full, before anything is done: who
// proposed it and why, where its trial stands, the warning for one made from
// runs that read outside text, the exact change line by line, each gate
// decision and each stage's report, and what its rehearsals wanted. When the
// wait will put it in use by itself, a band says when, with Withdraw beside it.

import Foundation
import LinkRecords
import Words

/// What a candidate's page draws.
public struct CandidateState: Sendable, Equatable {
    /// The candidate, or why it is not shown yet.
    public let candidate: SkillsRead<CandidateShown>
}

/// A candidate as its page shows it.
public struct CandidateShown: Sendable, Equatable {
    /// What kind of change it is: "A new skill".
    public let title: AppWords
    /// What it changes, named for an owner page: a skill's name, a tool's
    /// plain name, a setting read as words.
    public let target: PlainName
    /// Who proposed it and on which day.
    public let proposed: AppWords
    /// Why it was proposed, as the service wrote it.
    public let reason: MarkedText
    /// Where its trial stands, and the warning for outside text.
    public let lead: AppWords
    /// The band of a candidate the wait will put in use by itself.
    public let wait: CandidateWait?
    /// What the exact change is to: "The exact change: one new file".
    public let changeLabel: AppWords
    /// The change, line by line.
    public let change: [SkillsLine]
    /// What the note under the change says: its length, hidden characters,
    /// and whether only its start could be read.
    public let changeNote: AppWords
    /// Each gate decision and each stage's report, oldest first.
    public let evidence: [CandidateEvidence]
    /// How many actions its rehearsals wanted and did not get, when any.
    public let wanted: AppWords?
    /// Which presses the foot of the page offers.
    public let presses: CandidatePresses
    /// What the foot says under its presses.
    public let foot: AppWords?
    /// The candidate, which every press names.
    public let id: ConfigId
    /// The mark of the candidate as the page shows it, which a try or a
    /// promotion carries.
    public let candidateRev: Rev
}

/// The band of a candidate the wait will put in use by itself.
public struct CandidateWait: Sendable, Equatable {
    /// When: "Will be put in use on Thursday, December 10 at 4:40 PM, unless you
    /// say no".
    public let when: AppWords
    /// Why it will.
    public let why: AppWords
}

/// One gate decision or one stage's report.
public struct CandidateEvidence: Sendable, Equatable {
    /// What was run: "Gate, on practice tasks".
    public let title: AppWords
    /// What it found.
    public let detail: AppWords
    /// Its outcome's word.
    public let outcome: ShownValue
    /// Whether it passed.
    public let verdict: SkillsVerdict
}

/// The presses at the foot of a candidate's page.
public enum CandidatePresses: Sendable, Equatable {
    /// "Try it" and "Withdraw": its trial has not started.
    case tryOrWithdraw
    /// "Put in use" and "Withdraw": there is no trial for a change of its
    /// kind, so it is put in use without one.
    case putInUseOrWithdraw
    /// "Promote" and "Withdraw".
    case promoteOrWithdraw
    /// "Promote now" and "Withdraw": the wait will promote it by itself.
    case promoteNowOrWithdraw
    /// None: it is in use, withdrawn or gone back from.
    case none
}

/// The page from its read. `whole` is the change's texts whole once read,
/// where the answer held only their start. `attention` is the store's one list
/// of what needs the owner, which says whether a promotion waits for them.
public func candidateState(
    _ read: ReadState<CandidateGetReturns>, whole: CandidateWhole, attention: [AttentionEntry],
    now: Date, zone: DrawingZone
) -> CandidateState {
    CandidateState(
        candidate: skillsRead(read) { answer in
            let waitsForYou = attention.contains {
                $0.kind == .candidateReady && $0.candidate == answer.candidate.id
            }
            return candidateShown(
                answer, before: whole.before ?? answer.before, after: whole.after ?? answer.after,
                waitsForYou: waitsForYou, now: now, zone: zone)
        })
}

/// The page once the change's text is known as far as it can be read.
private func candidateShown(
    _ answer: CandidateGetReturns, before: MarkedText?, after: MarkedText, waitsForYou: Bool,
    now: Date, zone: DrawingZone
) -> CandidateShown {
    let candidate = answer.candidate
    let presses = candidatePresses(candidate)
    return CandidateShown(
        title: candidateTitle(candidate.surface, isNew: before == nil),
        target: skillsCandidateTarget(candidate.target, surface: candidate.surface),
        proposed: candidateProposed(candidate, moves: answer.moves, now: now, zone: zone),
        reason: candidate.reason,
        lead: candidateLead(
            candidate, reports: answer.reports, waitsForYou: waitsForYou, now: now, zone: zone),
        wait: presses == .promoteNowOrWithdraw ? candidateWait(candidate, zone: zone) : nil,
        changeLabel: before == nil
            ? "The exact change: one new file" : "The exact change, against the version in use",
        change: before.map { skillsChangedLines(from: $0, to: after) }
            ?? skillsAddedLines(after),
        changeNote: candidateChangeNote(candidate, before: before, after: after),
        evidence: answer.gate.map(candidateGateRow)
            + answer.reports.map { candidateReportRow($0, candidate: candidate) },
        wanted: candidateWanted(answer.reports),
        presses: presses,
        foot: candidateFoot(presses),
        id: candidate.id,
        candidateRev: candidate.candidateRev)
}

/// What kind of change it is. The target is drawn beside it, as record text
/// where it is a name the agent chose, which may hold any character.
private func candidateTitle(_ surface: Surface, isNew: Bool) -> AppWords {
    switch surface {
    case .skill: isNew ? "A new skill" : "A change to a skill"
    case .toolDescription: "A new wording for a tool"
    case .instructions: "A change to the standing instructions"
    case .settings: "A change to a setting"
    default: "A change"
    }
}

/// "Proposed by Lamplighter on Sunday": the day of its first move, or of its
/// stage when no move is saved.
private func candidateProposed(_ candidate: Candidate, moves: [Move], now: Date, zone: DrawingZone)
    -> AppWords
{
    let day = (moves.first { $0.candidate == candidate.id }?.at ?? candidate.stageSince).date
    let who: AppWords =
        candidate.proposedBy == "you" ? "Proposed by you" : "Proposed by Lamplighter"
    return who + " on " + skillsDay(day, now: now, in: zone) + "."
}

/// Where its trial stands, whether it waits for the owner, then the warning
/// for a change made from runs that read text from outside.
private func candidateLead(
    _ candidate: Candidate, reports: [StageReport], waitsForYou: Bool, now: Date,
    zone: DrawingZone
) -> AppWords {
    let stage: AppWords
    if let finished = reports.last(where: { $0.stage == "share" && $0.withinLimits }) {
        let date = finished.at.date
        stage =
            "Its trial finished on " + skillsDay(date, now: now, in: zone) + " at "
            + clockTime(date, in: zone)
            + (waitsForYou ? ", and it has waited for you since." : ".")
    } else {
        stage =
            candidate.stage == .suggested && candidate.notMeasured
            ? "It isn't in use yet, and there's no trial for it."
            : candidateStageWords(candidate.stage)
    }
    guard candidate.readOutside else { return stage }
    return stage + " Those runs read text from outside, so read every line."
}

/// Where a candidate stands, before its trial has finished.
private func candidateStageWords(_ stage: CandidateStage) -> AppWords {
    switch stage {
    case .suggested: "Its trial has not started."
    case .gatePassed: "It passed the gate, and its rehearsal has not started."
    case .shadow: "It is in a rehearsal beside real runs."
    case .share: "It runs on a share of real jobs."
    case .promoted: "It is in use."
    case .withdrawn: "It was withdrawn."
    case .reverted: "It was in use, and Lamplighter went back from it."
    default: "Its stage is one this app does not know."
    }
}

/// The presses its stage allows. A candidate on trial can be promoted at
/// any stage; the wait's time says the wait will do it otherwise.
private func candidatePresses(_ candidate: Candidate) -> CandidatePresses {
    switch candidate.stage {
    case .suggested: candidate.notMeasured ? .putInUseOrWithdraw : .tryOrWithdraw
    case .gatePassed, .shadow, .share:
        candidate.promoteAfter == nil ? .promoteOrWithdraw : .promoteNowOrWithdraw
    default: .none
    }
}

/// The band of a candidate the wait will put in use by itself.
private func candidateWait(_ candidate: Candidate, zone: DrawingZone) -> CandidateWait? {
    guard let after = candidate.promoteAfter else { return nil }
    return CandidateWait(
        when: "Will be put in use on " + skillsDayAhead(after.date, in: zone)
            + ", unless you say no",
        why:
            "The wait is switched on in Improvement, so this one goes in use by itself at that time. Withdraw it, or promote it now."
    )
}

/// "7 lines. No character in it is hidden." with the limit on a skill the
/// agent wrote, and a word when only the start could be read.
private func candidateChangeNote(_ candidate: Candidate, before: MarkedText?, after: MarkedText)
    -> AppWords
{
    let count = skillsLines(of: after).count
    var parts: [AppWords] = [
        count == 1 ? "1 line." : countWords(count) + " lines.",
        after.unseen.isEmpty
            ? "No character in it is hidden."
            : "It holds characters that do not show, and each is spelled out where it stands.",
    ]
    if candidate.surface == .skill && candidate.proposedBy != "you" {
        parts.append("A skill the agent writes for itself is 40 lines at most.")
    }
    if after.cut {
        parts.append("Only its start could be read, so read the rest before you promote it.")
    }
    if before?.cut == true {
        parts.append(
            "Only the start of the version in use could be read, so the lines past it show as added."
        )
    }
    return AppWords.joined(parts, separator: " ")
}

/// One gate decision: the set it ran on and what changed.
private func candidateGateRow(_ decision: GateDecision) -> CandidateEvidence {
    let counts = skillsUpDownSame(up: decision.up, down: decision.down, same: decision.same) + "."
    let isHeldOut = decision.set == "held_out"
    return CandidateEvidence(
        title: isHeldOut ? "Gate, on held-back tasks" : "Gate, on practice tasks",
        detail: isHeldOut ? "Tasks never used while the change was made. " + counts : counts,
        outcome: SkillsWords.shown(decision.outcome, in: SkillsWords.gateOutcome),
        verdict: decision.outcome == "keep"
            ? .passed : decision.outcome == "reject" ? .failed : .unclear)
}

/// One stage's report: the rehearsal, or the share of real jobs.
private func candidateReportRow(_ report: StageReport, candidate: Candidate) -> CandidateEvidence {
    let runs = report.runs.count
    let title: AppWords =
        report.stage == "shadow"
        ? "Rehearsal beside " + countWords(runs) + (runs == 1 ? " real run" : " real runs")
        : candidateShare(candidate.sharePermille) + ", " + countWords(runs)
            + (runs == 1 ? " checked run" : " checked runs")
    let detail: AppWords =
        if !report.withinLimits {
            "Stopped: "
                + (report.why.map { SkillsWords.shown($0, in: SkillsWords.stageWhy) }
                    .map(candidateWhyWords) ?? "it went outside the rollout's limits") + "."
        } else if report.stage == "shadow" {
            "Every change and every outward action was refused. It stayed within the rollout's limits."
        } else {
            "Its checked runs stayed within the rollout's limits."
        }
    return CandidateEvidence(
        title: title, detail: detail,
        outcome: .words(report.withinLimits ? "Within limits" : "Outside limits"),
        verdict: report.withinLimits ? .passed : .failed)
}

/// A stage's reason as words in a sentence. A reason the app does not know
/// is named as it was written.
private func candidateWhyWords(_ shown: ShownValue) -> AppWords {
    switch shown {
    case .words(let words): words
    case .notKnown: "a reason this app does not know"
    }
}

/// "A fifth of real jobs".
private func candidateShare(_ permille: Int?) -> AppWords {
    switch permille {
    case 500: "Half of real jobs"
    case 250: "A quarter of real jobs"
    case 200: "A fifth of real jobs"
    case 100: "A tenth of real jobs"
    case let permille?: countWords(permille) + " in 1,000 real jobs"
    case nil: "A share of real jobs"
    }
}

/// How many actions its rehearsals wanted and did not get. The contract
/// gives only the count.
private func candidateWanted(_ reports: [StageReport]) -> AppWords? {
    let wanted = reports.filter { $0.stage == "shadow" }.reduce(0) { $0 + $1.wanted }
    guard wanted > 0 else { return nil }
    return wanted == 1
        ? "Its rehearsals wanted 1 action they did not get, as every outward action in a rehearsal is answered no."
        : "Its rehearsals wanted " + countWords(wanted)
            + " actions they did not get, as every outward action in a rehearsal is answered no."
}

/// What the foot says under its presses.
private func candidateFoot(_ presses: CandidatePresses) -> AppWords? {
    switch presses {
    case .tryOrWithdraw:
        "Trying it runs the gate on practice and held-back tasks, then a rehearsal and a share of real jobs. It spends from this month's limits. Withdrawing is a press."
    case .promoteOrWithdraw:
        "Promoting makes this the version in use for every new run. A run that is open keeps the version it started on. Going back to the earlier one takes the stronger confirmation too. Withdrawing is a press."
    case .promoteNowOrWithdraw:
        "If the wait puts it in use, the history says \"Put in use by the wait\", never \"Promoted by you\". You can still go back to the earlier version afterwards."
    case .putInUseOrWithdraw, .none: nil
    }
}

/// A suggestion's two texts whole, where the answer held only their start
/// and the rest has been read. Nil where nothing more was read.
public struct CandidateWhole: Sendable, Equatable {
    /// The version in use's text.
    public var before: MarkedText?
    /// The change's text.
    public var after: MarkedText?

    /// Nothing read yet.
    public init(before: MarkedText? = nil, after: MarkedText? = nil) {
        self.before = before
        self.after = after
    }
}

/// The whole of a suggestion's text when the answer held only its start,
/// read through the source's link. Nil when it cannot be read whole.
@MainActor public func candidateWholeChange(_ cut: MarkedText, from source: Source) async
    -> MarkedText?
{
    await readWhole(cut, client: source.client)
}
