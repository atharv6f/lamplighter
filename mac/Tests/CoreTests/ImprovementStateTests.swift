// The page "Improvement": the changes being tried and those that ended, what
// put each in use, the way back on the version in use, the limits with a
// paid model and with only the model on this Mac, and the wait.

import LinkRecords
import Testing
import Words

@testable import Core

private let limits = LoopLimits(
    monthCost: 20_000_000, monthSpent: 3_100_000, heldOutUses: 4, heldOutUsed: 1,
    machineHours: 12, machineHoursUsed: 3, onlyIdleOnPower: true)

private let promotedAt = skillsAt("2026-11-23T09:00:00Z")

private func loop(
    moves: [Move] = [], limits: LoopLimits = limits,
    wait: WaitRule = WaitRule(on: false, afterPromotions: 10, hours: 48, streak: 3)
)
    -> ImprovementGetReturns
{
    ImprovementGetReturns(
        active: ConfigId(rawValue: "cfg-invoice"), goBackTo: ConfigId(rawValue: "cfg-before"),
        limits: limits, wait: wait, moves: moves, rev: Rev(rawValue: "i"), atPos: 3)
}

private func page(
    _ candidates: [Candidate], loop: ImprovementGetReturns = loop(),
    attention: [AttentionEntry] = [], onlyThisMac: Bool = false
) throws -> ImprovementShown {
    let state = improvementState(
        .loaded(loop),
        candidates: .loaded(
            CandidateListReturns(candidates: candidates, rev: Rev(rawValue: "c"), atPos: 3)),
        attention: attention, onlyThisMac: onlyThisMac, zone: skillsLondon)
    guard case .shown(let shown) = state.page else {
        Issue.record("the page is not shown: \(state)")
        throw CancellationError()
    }
    return shown
}

@Test func aChangeOnTrialWaitingForTheOwnerSaysSo() throws {
    let shown = try page([madeUpCandidate()], attention: [candidateReadyEntry()])
    #expect(shown.beingTried.count == 1)
    #expect(shown.beingTried[0].title == .words("A skill"))
    #expect(shown.beingTried[0].outcome == .words("Waits for you"))
    #expect(shown.beingTried[0].waitsForYou)
    #expect(shown.beingTried[0].detail == "Gate passed, and rehearsed. On a share of real jobs.")
    #expect(shown.changes.isEmpty)
}

@Test func endedChangesAreNewestFirstAndSayWhatPutThemInUse() throws {
    let inUse = madeUpCandidate("cfg-invoice", stage: .promoted, since: promotedAt)
    let withdrawn = madeUpCandidate(
        "cfg-dropped", stage: .withdrawn, since: skillsAt("2026-12-01T09:00:00Z"))
    let moves = [
        Move(
            at: Time(skillsAt("2026-12-01T09:00:00Z")), stage: .withdrawn,
            candidate: withdrawn.id, approved: WhoApproved(by: "rule"), why: "worse"),
        Move(
            at: Time(promotedAt), stage: .promoted, candidate: inUse.id,
            approved: WhoApproved(by: "wait")),
    ]
    let shown = try page([inUse, withdrawn], loop: loop(moves: moves))
    #expect(shown.changes.map(\.id) == [withdrawn.id, inUse.id])
    #expect(
        shown.changes[0].detail
            == "Withdrawn on December 1: its runs did worse. It went no further.")
    #expect(shown.changes[0].outcome == .words("Withdrawn"))
    #expect(shown.changes[0].verdict == .failed)
    #expect(shown.changes[1].detail == "In use since November 23.")
    #expect(shown.changes[1].outcome == .words("Put in use by the wait"))
    // Only the version in use carries the way back.
    #expect(shown.changes[1].goBackTo == ConfigId(rawValue: "cfg-before"))
    #expect(shown.changes[0].goBackTo == nil)
}

@Test func aPaidModelsLimitsAreMoneyAndTheHeldBackTasks() throws {
    let shown = try page([])
    #expect(shown.limits.map(\.title) == ["Money", "Held-back tasks"])
    #expect(shown.limits[0].detail == "Trials for changes have cost $3.10 of the $20.00 you allow.")
    #expect(shown.limits[0].control == .changeInSettings)
    #expect(shown.limits[1].control == .said("1 of 4"))
    #expect(shown.limitsNote == nil)
}

@Test func heldBackTasksUsedUpSayNoTrialStartsAndNeverOneCountPastTheOther() throws {
    func heldBack(used: Int) throws -> ImprovementLimit {
        let limits = LoopLimits(
            monthCost: 20_000_000, monthSpent: 0, heldOutUses: 4, heldOutUsed: used,
            machineHours: nil, machineHoursUsed: nil, onlyIdleOnPower: false)
        return try page([], loop: loop(limits: limits)).limits[1]
    }
    let three = try heldBack(used: 3)
    #expect(three.control == .said("3 of 4"))
    let four = try heldBack(used: 4)
    #expect(four.control == .said("Used up"))
    #expect(
        four.detail
            == "Used 4 times this month, and 4 are allowed, so no trial starts until next month. Kept few, so they stay a fair test."
    )
    let six = try heldBack(used: 6)
    #expect(six.control == .said("Used up"))
    #expect(
        six.detail
            == "Used 6 times this month, and 4 are allowed, so no trial starts until next month. Bench runs started outside the loop count too, so this month's count is past the limit. Kept few, so they stay a fair test."
    )
    #expect(!six.detail.text.contains("6 of 4"))
}

@Test func withOnlyTheModelOnThisMacTimeTakesTheirPlaceOfMoney() throws {
    let unspent = LoopLimits(
        monthCost: 20_000_000, monthSpent: 0, heldOutUses: 4, heldOutUsed: 1, machineHours: 12,
        machineHoursUsed: 3, onlyIdleOnPower: true)
    let shown = try page([], loop: loop(limits: unspent), onlyThisMac: true)
    #expect(
        shown.limits.map(\.title) == ["Held-back tasks", "Time on this Mac", "When trials run"])
    #expect(shown.limits[1].detail == "3 hours of the 12 you allow")
    #expect(shown.limits[1].control == .changeHours)
    #expect(shown.limits[2].control == .said("On power, idle"))
    #expect(shown.limitsNote != nil)
}

@Test func moneySpentThisMonthStaysShownWithOnlyTheModelOnThisMac() throws {
    // Trials earlier in the month ran on a paid model; the month's limit on
    // money still holds the next one back.
    let shown = try page([], onlyThisMac: true)
    #expect(
        shown.limits.map(\.title)
            == ["Money", "Held-back tasks", "Time on this Mac", "When trials run"])
    #expect(shown.limits[0].detail == "Trials for changes have cost $3.10 of the $20.00 you allow.")
    #expect(shown.limitsNote?.text.hasPrefix("No money is spent") == false)
}

@Test func theWaitSaysItsRulesOwnNumbers() throws {
    let off = try page([]).wait
    #expect(!off.isOn)
    #expect(off.note == "Off: nothing is put in use unless you promote it.")
    let on = try page(
        [], loop: loop(wait: WaitRule(on: true, afterPromotions: 10, hours: 48, streak: 3))
    ).wait
    #expect(on.note == "On: you have promoted 3 in a row so far.")
    #expect(
        on.detail.description.hasPrefix(
            "After you have promoted 10 changes in a row, the next one goes in use by itself 48 hours after its trial"
        ))
}

@Test func aToolIsNamedInPlainWordsASettingReadAsWordsAndASkillByItsName() throws {
    let shown = try page([
        madeUpCandidate("cfg-skill"),
        madeUpCandidate("cfg-own-tool", surface: .toolDescription, target: "search_files"),
        madeUpCandidate("cfg-mail", surface: .toolDescription, target: "gmail__search_mail"),
        madeUpCandidate("cfg-setting", surface: .settings, target: "loop.max_steps"),
    ])
    let named = Dictionary(
        uniqueKeysWithValues: shown.beingTried.map { ($0.id.rawValue, $0.target) })
    #expect(named["cfg-skill"] == .named(RecordText("release-notes")))
    #expect(named["cfg-own-tool"] == .words("Search files"))
    #expect(named["cfg-mail"] == .named(RecordText("Search mail")))
    #expect(named["cfg-setting"] == .named(RecordText("Loop max steps")))
}
