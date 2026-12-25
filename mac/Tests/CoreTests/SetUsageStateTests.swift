// The usage page: today against the caps in the owner's time, the week's
// bars with a day of calls that had no price never drawn as $0.00, the page
// with no money when only the model on this Mac works, typed caps read as
// the act takes them, and a raised cap drawing the challenge's own lines on
// a card while a lowered one ends at once.

import Foundation
import LinkRecords
import TestKit
import Testing
import Words

@testable import Core

private let facts = LinkFacts(hello: MadeUp.hello(["link", "watch", "usage", "models"]))
private let zone = DrawingZone(ownerZone: "America/Los_Angeles", orThisMacs: "UTC")
/// Midnight UTC, which is 4:00 PM the day before in the owner's zone.
private let resets = Time(Date(timeIntervalSince1970: 1_796_947_200))

private let usage = ReadState<UsageGetReturns>.loaded(
    UsageGetReturns(
        today: DayUse(
            day: Day(rawValue: "2026-12-11"), resetsAt: resets, spent: 400_000, cap: 3_000_000,
            unpricedCalls: 11, runs: 14, capRuns: 100),
        days: [
            DayCost(
                day: Day(rawValue: "2026-12-11"), cost: 400_000, unpricedCalls: 11, runs: 14,
                byModel: ["made-up-paid": 310_000, "made-up-other": 90_000]),
            DayCost(
                day: Day(rawValue: "2026-12-10"), cost: 0, unpricedCalls: 5, runs: 3, byModel: [:]),
            DayCost(
                day: Day(rawValue: "2026-12-09"), cost: 1_070_000, unpricedCalls: 0, runs: 9,
                byModel: ["made-up-paid": 1_070_000]),
        ],
        runLimits: RunLimits(steps: 40, seconds: 1_200, tokens: 200_000, cost: 1_000_000),
        codingLimits: RunLimits(steps: 80, seconds: 3_600, tokens: 400_000, cost: 3_000_000),
        moveUps: ["struggled": 2, "repair": 1], atPos: 3))

private func models(_ choice: RouteChoice) -> ReadState<ModelListReturns> {
    .loaded(
        ModelListReturns(
            models: [
                Model(
                    name: "made-up-paid", label: "Made-Up Paid 5", onThisMac: false,
                    priced: true, keySet: true)
            ], choice: choice, routes: [:], movedUp: 0,
            rev: Rev(rawValue: "made-up-rev"), atPos: 2))
}

@MainActor private func page(
    _ choice: RouteChoice = .thisMacFirst, presses: SetUsagePresses = SetUsagePresses(acts: nil)
) -> SetUsageState {
    setUsageState(
        SetUsageInputs(
            state: .serving, usage: usage, models: models(choice), facts: facts, zone: zone),
        presses: presses)
}

private func read(_ state: SetUsageState) -> SetUsageRead? {
    if case .read(let read) = state.shown { return read }
    return nil
}

@MainActor @Test func todayIsCountedAgainstItsCapsAndStartsAgainInTheOwnersTime() {
    let shown = read(page())
    #expect(
        shown?.spend
            == SetUsageMeter(
                count: "$0.40", ofCap: "of $3.00 today", share: 400_000.0 / 3_000_000,
                resets: "Starts again at 4:00 PM"))
    #expect(shown?.runs.count == "14")
    #expect(shown?.runs.ofCap == "of 100 runs today")
    #expect(shown?.unpricedToday == "11 calls today had no price, and are in no sum.")
    #expect(shown?.movedUp == "3 runs moved up to the paid model in these days.")
    #expect(
        shown?.byModel == [
            SetUsageModelCost(model: RecordText("Made-Up Paid 5"), cost: "$0.31"),
            // A model the settings no longer list goes by the name it had.
            SetUsageModelCost(model: RecordText("made-up-other"), cost: "$0.09"),
        ])
}

@MainActor @Test func aDayOfCallsWithNoPriceIsNeverDrawnAsNothingSpent() {
    let week = read(page())?.week
    #expect(week?.map(\.label) == [.words("Wed"), .words("Thu"), .words("Today")])
    #expect(week?.map(\.cost) == ["$1.07", "no price", "$0.40"])
    #expect(week?.map(\.height) == [1, 0, 400_000.0 / 1_070_000])
    #expect(week?.last?.isToday == true)
    #expect(read(page())?.weekTotal == "$1.47")
}

@MainActor @Test func withOnlyTheModelOnThisMacTheMoneyIsTakenOut() {
    let local = page(.thisMacOnly)
    #expect(local.local)
    let shown = read(local)
    #expect(shown?.spend == nil)
    #expect(shown?.week == [])
    #expect(shown?.byModel == [])
    #expect(shown?.limits.dayCost == nil)
    let localRun: AppWords =
        "A chore or a job stops after 40 steps or 20 minutes. A coding run after 80 "
        + "steps or 60 minutes."
    #expect(shown?.limits.oneRun == localRun)
    let paidRun: AppWords =
        "A chore or a job stops after 20 minutes or $1.00. A coding run after 60 "
        + "minutes or $3.00."
    #expect(read(page())?.limits.oneRun == paidRun)
}

@Test func typedCapsAreReadAsTheActTakesThem() {
    #expect(SetUsageTyped.dollars("3") == 3_000_000)
    #expect(SetUsageTyped.dollars("$3.5") == 3_500_000)
    #expect(SetUsageTyped.dollars(" 0.05 ") == 50_000)
    for refused in ["", "$", "3.", ".5", "3.005", "-1", "3,00", "１"] {
        #expect(SetUsageTyped.dollars(refused) == nil)
    }
    #expect(SetUsageTyped.count("100") == 100)
    #expect(SetUsageTyped.count("1.5") == nil)
    #expect(
        SetUsageTyped.runLimits(steps: "40", minutes: "20", tokens: "200000", cost: "1")
            == RunLimits(steps: 40, seconds: 1_200, tokens: 200_000, cost: 1_000_000))
    #expect(SetUsageTyped.runLimits(steps: "40", minutes: "", tokens: "1", cost: "1") == nil)
    // A run's limit is often millions of tokens: the trial's is four million.
    #expect(
        SetUsageTyped.runLimits(steps: "40", minutes: "20", tokens: "4000000", cost: "1")?.tokens
            == 4_000_000)
    #expect(SetUsageTyped.tokens("1000000001") == nil)
    #expect(SetUsageTyped.count("1000001") == nil)
}

/// A challenge to raise the day's cap, with the service's own lines.
private let raiseChallenge = Challenge(
    id: ChallengeId(rawValue: "made-up-raise"), level: .press,
    statement: [
        MarkedText(text: "Raise the day's cap", source: .harness, unseen: [], cut: false),
        MarkedText(text: "from $3.00 to $5.00", source: .harness, unseen: [], cut: false),
    ],
    accepts: [], expiresAt: Time(Date(timeIntervalSince1970: 1_796_854_564)))

@MainActor @Test(.timeLimit(.minutes(1))) func raisingACapDrawsTheChallengesOwnLinesOnACard()
    async
{
    let rig = ActRig(capabilities: ["link", "usage"])
    let farEnd = await rig.link.connect()
    let presses = SetUsagePresses(acts: rig.runner)
    async let raised: Void = presses.setDayCost(5_000_000)
    let sent = await sentCall(farEnd)
    #expect(sent["method"] == .string("usage.set_caps"))
    guard case .object(let params) = sent["params"] else {
        Issue.record("no params")
        return
    }
    #expect(params["day_cost"] == .int(5_000_000))
    await farEnd.write(
        refusalLine(
            callNumber(sent),
            madeUpRefusal("confirmation_needed", kind: .needsUser, challenge: raiseChallenge)))
    await raised
    #expect(presses.caps?.card?.challenge.statement == raiseChallenge.statement)
    guard case .read(let shown) = page(presses: presses).shown else {
        Issue.record("not read")
        return
    }
    #expect(shown.limits.act == .confirming(raiseChallenge))
}

@MainActor @Test(.timeLimit(.minutes(1))) func loweringACapEndsAtOnce() async {
    let rig = ActRig(capabilities: ["link", "usage"])
    let farEnd = await rig.link.connect()
    let presses = SetUsagePresses(acts: rig.runner)
    async let lowered: Void = presses.setDayRuns(50)
    let sent = await sentCall(farEnd)
    await farEnd.write(resultLine(callNumber(sent), UsageSetCapsReturns(atPos: 4)))
    await lowered
    #expect(presses.caps?.card == nil)
    #expect(presses.caps?.state == .done)
}

@MainActor @Test func theLimitChangedLastIsKnownSoWhatCameBackStandsBesideIt() async {
    let presses = SetUsagePresses(acts: nil)
    #expect(presses.pressedLast == nil)
    await presses.setDayRuns(299)
    #expect(presses.pressedLast == .dayRuns)
    await presses.setDayCost(5_000_000)
    #expect(presses.pressedLast == .dayCost)
    await presses.setRunLimits(RunLimits(steps: 9, seconds: 60, tokens: 1_000, cost: 50_000))
    #expect(presses.pressedLast == .oneRun)
}

@MainActor @Test func countsThatStartAgainAtMidnightSaySo() {
    guard case .loaded(let answer) = usage else { return }
    let today = answer.today
    // The service's next midnight in the owner's zone: 8:00 AM UTC.
    let midnight = Time(Date(timeIntervalSince1970: 1_796_976_000))
    let atMidnight = UsageGetReturns(
        today: DayUse(
            day: today.day, resetsAt: midnight, spent: today.spent, cap: today.cap,
            unpricedCalls: today.unpricedCalls, runs: today.runs, capRuns: today.capRuns),
        days: answer.days, runLimits: answer.runLimits, codingLimits: answer.codingLimits,
        moveUps: answer.moveUps, atPos: answer.atPos)
    let shown = setUsageState(
        SetUsageInputs(
            state: .serving, usage: .loaded(atMidnight), models: models(.thisMacFirst),
            facts: facts, zone: zone),
        presses: SetUsagePresses(acts: nil))
    guard case .read(let read) = shown.shown else {
        Issue.record("The page did not read")
        return
    }
    #expect(read.runs.resets == "Starts again at midnight")
}
