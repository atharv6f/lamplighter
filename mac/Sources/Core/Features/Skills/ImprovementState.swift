// The page "Improvement": what is being tried and its stage, every change
// so far and what put it in use, going back from the version in use, the
// limits on trials this month, and the wait that may put a change in use by
// itself. With only the model on this Mac, money is taken out and time on
// this Mac is limited instead.

import Foundation
import LinkRecords
import Words

/// What the page "Improvement" draws.
public struct ImprovementState: Sendable, Equatable {
    /// The page's parts, or why they are not shown yet.
    public let page: SkillsRead<ImprovementShown>
}

/// The page's parts once its reads are in.
public struct ImprovementShown: Sendable, Equatable {
    /// The changes being tried.
    public let beingTried: [ImprovementRow]
    /// The changes that ended, newest first.
    public let changes: [ImprovementRow]
    /// The limits on trials this month.
    public let limits: [ImprovementLimit]
    /// What the limits group says under it, with only the model on this Mac.
    public let limitsNote: AppWords?
    /// The wait: whether it is on, and what it does.
    public let wait: ImprovementWait
}

/// One change, as a row of "Being tried" or "Changes so far".
public struct ImprovementRow: Sendable, Equatable {
    /// What kind of thing it changes: "A skill".
    public let title: ShownValue
    /// What it changes.
    public let target: PlainName
    /// Where it stands, and since when.
    public let detail: AppWords
    /// Its outcome's word.
    public let outcome: ShownValue
    /// Whether it passed.
    public let verdict: SkillsVerdict
    /// Whether a promotion of it waits for the owner, as the one list of
    /// what needs the owner says.
    public let waitsForYou: Bool
    /// The candidate, which "Look" opens.
    public let id: ConfigId
    /// The version going back puts in use, on the row of the version in use.
    public let goBackTo: ConfigId?
}

/// A limit on trials this month: its name, how much of it is used, and what
/// stands at its right.
public struct ImprovementLimit: Sendable, Equatable {
    /// The limit's name.
    public let title: AppWords
    /// How much of it is used.
    public let detail: AppWords
    /// What stands at its right.
    public let control: ImprovementLimitControl
}

/// What stands at the right of a limit.
public enum ImprovementLimitControl: Sendable, Equatable {
    /// A quiet word: "1 of 4".
    case said(AppWords)
    /// "Change", which opens the settings page of the day's and the month's
    /// limits.
    case changeInSettings
    /// "Change", which sets the month's hours on this Mac in place.
    case changeHours
}

/// The wait, as its settings row says it.
public struct ImprovementWait: Sendable, Equatable {
    /// Whether it is on.
    public let isOn: Bool
    /// What it does, with the rule's own numbers.
    public let detail: AppWords
    /// What its state means, under the row.
    public let note: AppWords
}

/// The page from its reads and the store's one list of what needs the owner.
public func improvementState(
    _ improvement: ReadState<ImprovementGetReturns>,
    candidates: ReadState<CandidateListReturns>, attention: [AttentionEntry],
    onlyThisMac: Bool, zone: DrawingZone
) -> ImprovementState {
    ImprovementState(
        page: skillsRead(improvement, candidates) { loop, list in
            let waiting = Set(
                attention.filter { $0.kind == .candidateReady }.compactMap(\.candidate))
            let tried: Set<CandidateStage> = [.suggested, .gatePassed, .shadow, .share]
            return ImprovementShown(
                beingTried: list.candidates.filter { tried.contains($0.stage) }.map {
                    improvementTriedRow($0, waitsForYou: waiting.contains($0.id))
                },
                changes: list.candidates.filter { !tried.contains($0.stage) }
                    .sorted { $0.stageSince > $1.stageSince }
                    .map { improvementEndedRow($0, loop: loop, zone: zone) },
                limits: onlyThisMac
                    ? improvementLimitsOnThisMac(loop.limits) : improvementLimits(loop.limits),
                limitsNote: onlyThisMac ? improvementNoteOnThisMac(loop.limits) : nil,
                wait: improvementWait(loop.wait))
        })
}

/// A change being tried: where its trial stands.
private func improvementTriedRow(_ candidate: Candidate, waitsForYou: Bool) -> ImprovementRow {
    let detail: AppWords =
        switch candidate.stage {
        case .suggested: "Its trial has not started."
        case .gatePassed: "Gate passed. Its rehearsal has not started."
        case .shadow: "Gate passed. In a rehearsal beside real runs."
        default: "Gate passed, and rehearsed. On a share of real jobs."
        }
    return ImprovementRow(
        title: SkillsWords.surface.shown(candidate.surface),
        target: skillsCandidateTarget(candidate.target, surface: candidate.surface),
        detail: detail,
        outcome: waitsForYou
            ? .words(SkillsWords.waitsForYou) : SkillsWords.candidateStage.shown(candidate.stage),
        verdict: .unclear, waitsForYou: waitsForYou, id: candidate.id, goBackTo: nil)
}

/// A change that ended: in use and what put it there, withdrawn and why, or
/// gone back from. The version in use carries the way back.
private func improvementEndedRow(
    _ candidate: Candidate, loop: ImprovementGetReturns, zone: DrawingZone
) -> ImprovementRow {
    let since = dayAndWholeMonth(candidate.stageSince.date, in: zone)
    let detail: AppWords
    let outcome: ShownValue
    let verdict: SkillsVerdict
    switch candidate.stage {
    case .promoted:
        detail = "In use since " + since + "."
        // The newest move of this candidate says what put it in use.
        let move = loop.moves.first { $0.candidate == candidate.id && $0.stage == .promoted }
        outcome = SkillsWords.shown(move?.approved.by ?? "you", in: SkillsWords.approvedBy)
        verdict = .passed
    case .withdrawn:
        // The reason is part of a sentence, so it goes in the detail, and
        // only when the app has words for it.
        let move = loop.moves.first { $0.candidate == candidate.id && $0.stage == .withdrawn }
        let why = move?.why.flatMap { SkillsWords.stageWhy[$0] }
        detail = "Withdrawn on " + since + (why.map { ": " + $0 } ?? "") + ". It went no further."
        outcome = .words("Withdrawn")
        verdict = .failed
    default:
        detail = "In use until " + since + ", when Lamplighter went back from it."
        outcome = .words("Gone back from")
        verdict = .unclear
    }
    let isInUse = candidate.stage == .promoted && loop.active == candidate.id
    return ImprovementRow(
        title: SkillsWords.surface.shown(candidate.surface),
        target: skillsCandidateTarget(candidate.target, surface: candidate.surface),
        detail: detail, outcome: outcome,
        verdict: verdict, waitsForYou: false, id: candidate.id,
        goBackTo: isInUse ? loop.goBackTo : nil)
}

/// The limits with a paid model: money, and the held-back tasks.
private func improvementLimits(_ limits: LoopLimits) -> [ImprovementLimit] {
    [improvementMoney(limits), improvementHeldOut(limits)]
}

/// The money's row: what this month's trials cost of what the owner allows.
private func improvementMoney(_ limits: LoopLimits) -> ImprovementLimit {
    ImprovementLimit(
        title: "Money",
        detail: "Trials for changes have cost " + moneyWords(limits.monthSpent) + " of the "
            + moneyWords(limits.monthCost) + " you allow.",
        control: .changeInSettings)
}

/// The note under the limits with only the model on this Mac. Trials on it
/// cost no money, but trials earlier this month on a paid model may have,
/// and the month's limit on money still holds a trial back.
private func improvementNoteOnThisMac(_ limits: LoopLimits) -> AppWords {
    limits.monthSpent > 0
        ? "A trial on the model on this Mac costs no money, so time and timing are what is limited now. Trials earlier this month cost money, and they still count toward its limit."
        : "No money is spent: the model on this Mac has no price. A trial costs the Mac instead, so time and timing are what is limited."
}

/// The limits with only the model on this Mac: the money when trials this
/// month cost some, the held-back tasks, time on this Mac, and when trials
/// run.
private func improvementLimitsOnThisMac(_ limits: LoopLimits) -> [ImprovementLimit] {
    let time: AppWords =
        if let hours = limits.machineHours {
            "\(countWords(limits.machineHoursUsed ?? 0)) hours of the \(countWords(hours)) you allow"
        } else {
            "Not limited"
        }
    let when: ImprovementLimit =
        limits.onlyIdleOnPower
        ? ImprovementLimit(
            title: "When trials run",
            detail:
                "Only while the Mac is on power and nobody is using it. A trial pauses the moment you do.",
            control: .said("On power, idle"))
        : ImprovementLimit(
            title: "When trials run",
            detail: "Whenever a trial is due, also while you use the Mac.",
            control: .said("Any time"))
    let money = limits.monthSpent > 0 ? [improvementMoney(limits)] : []
    return money + [
        improvementHeldOut(limits),
        ImprovementLimit(title: "Time on this Mac", detail: time, control: .changeHours),
        when,
    ]
}

/// "Used 1 of 4 times. Kept few, so they stay a fair test." Once the uses
/// reach the limit, the row says no trial starts this month. The count can
/// pass the limit: every experiment started on the held-back tasks counts,
/// and only the loop's own trials stop at the limit, so a bench run started
/// by hand still adds one. "6 of 4" would read as a broken count.
private func improvementHeldOut(_ limits: LoopLimits) -> ImprovementLimit {
    let used = limits.heldOutUsed
    let allowed = limits.heldOutUses
    guard used >= allowed else {
        return ImprovementLimit(
            title: "Held-back tasks",
            detail:
                "Used \(countWords(used)) of \(countWords(allowed)) times. Kept few, so they stay a fair test.",
            control: .said("\(countWords(used)) of \(countWords(allowed))"))
    }
    let over: AppWords =
        used > allowed
        ? " Bench runs started outside the loop count too, so this month's count is past the limit."
        : ""
    return ImprovementLimit(
        title: "Held-back tasks",
        detail:
            "Used \(countWords(used)) times this month, and \(countWords(allowed)) are allowed, so no trial starts until next month."
            + over + " Kept few, so they stay a fair test.",
        control: .said("Used up"))
}

/// The wait's row, with the rule's own numbers.
private func improvementWait(_ wait: WaitRule) -> ImprovementWait {
    ImprovementWait(
        isOn: wait.on,
        detail:
            "After you have promoted \(countWords(wait.afterPromotions)) changes in a row, the next one goes in use by itself \(countWords(wait.hours)) hours after its trial, unless you say no. Never for a change made after outside text, or one that changes a tool's description.",
        note: wait.on
            ? "On: you have promoted \(countWords(wait.streak)) in a row so far."
            : "Off: nothing is put in use unless you promote it.")
}
