// The usage page: today against the limits in the owner's time, and with
// none, the week's bars with a day of calls that had no price never drawn as
// $0.00, the page with no money when only the model on this Mac works, what
// is typed read as the act takes it, and a change that leaves the other
// limits as they stand.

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

private let someLimits = UsageLimits(dayCost: 3_000_000, dayRuns: 100, runSeconds: 1_200)
private let usage = answer(someLimits)

private func answer(_ limits: UsageLimits, resetsAt: Time = resets) -> UsageGetReturns {
    UsageGetReturns(
        today: DayUse(
            day: Day(rawValue: "2026-12-11"), resetsAt: resetsAt, spent: 400_000,
            cap: limits.dayCost, unpricedCalls: 11, runs: 14, capRuns: limits.dayRuns),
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
        limits: limits, moveUps: ["struggled": 2, "repair": 1], atPos: 3)
}

private func models(_ choice: RouteChoice) -> ReadState<ModelListReturns> {
    .loaded(
        ModelListReturns(
            models: [
                Model(
                    name: "made-up-paid", label: "Made-Up Paid 5", onThisMac: false,
                    priced: true, keySet: true, thinking: [])
            ], choice: choice, routes: [:], movedUp: 0,
            rev: Rev(rawValue: "made-up-rev"), atPos: 2))
}

private func page(_ choice: RouteChoice = .thisMacFirst, _ read: UsageGetReturns = usage)
    -> SetUsageState
{
    setUsageState(
        SetUsageInputs(
            state: .serving, usage: .loaded(read), models: models(choice), facts: facts,
            zone: zone))
}

private func read(_ state: SetUsageState) -> SetUsageRead? {
    if case .read(let read) = state.shown { return read }
    return nil
}

@Test func todayIsCountedAgainstItsLimitsAndStartsAgainInTheOwnersTime() {
    let shown = read(page())
    #expect(
        shown?.spend
            == SetUsageMeter(
                count: "$0.40", of: "of $3.00 today",
                nearing: SetUsageNearing(
                    share: 400_000.0 / 3_000_000, resets: "Starts again at 4:00 PM")))
    #expect(shown?.runs.count == "14")
    #expect(shown?.runs.of == "of 100 runs today")
    #expect(shown?.unpricedToday == "11 calls today had no price, and are in no sum.")
    #expect(shown?.movedUp == "3 runs moved up to the paid model in these days.")
    #expect(
        shown?.byModel == [
            SetUsageModelCost(model: RecordText("Made-Up Paid 5"), cost: "$0.31"),
            // A model the settings no longer list goes by the name it had.
            SetUsageModelCost(model: RecordText("made-up-other"), cost: "$0.09"),
        ])
}

@Test func withNoLimitTodayIsOnlyCounted() {
    let shown = read(page(.thisMacFirst, answer(UsageLimits())))
    #expect(shown?.spend == SetUsageMeter(count: "$0.40", of: "today", nearing: nil))
    #expect(shown?.runs == SetUsageMeter(count: "14", of: "runs today", nearing: nil))
    let rows = (shown?.limits.day ?? []) + (shown?.limits.run ?? [])
    #expect(rows.map(\.limit) == SetUsageLimit.allCases)
    #expect(rows.allSatisfy { $0.shown.isEmpty })
}

@Test func eachLimitIsShownAsItIsTyped() {
    let limits = read(page())?.limits
    #expect(limits?.day.map(\.shown) == ["$3.00", "100"])
    #expect(limits?.run.map(\.shown) == ["", "20", ""])
    #expect(limits?.saved == someLimits)
}

@Test func aDayOfCallsWithNoPriceIsNeverDrawnAsNothingSpent() {
    let week = read(page())?.week
    #expect(week?.map(\.label) == [.words("Wed"), .words("Thu"), .words("Today")])
    #expect(week?.map(\.cost) == ["$1.07", "no price", "$0.40"])
    #expect(week?.map(\.height) == [1, 0, 400_000.0 / 1_070_000])
    #expect(week?.last?.isToday == true)
    #expect(read(page())?.weekTotal == "$1.47")
}

@Test func withOnlyTheModelOnThisMacTheMoneyIsTakenOut() {
    let local = page(.thisMacOnly)
    #expect(local.local)
    let shown = read(local)
    #expect(shown?.spend == nil)
    #expect(shown?.week == [])
    #expect(shown?.byModel == [])
    #expect(shown?.limits.day.map(\.limit) == [.dayRuns])
    #expect(shown?.limits.run.map(\.limit) == [.runSeconds, .runSteps])
}

@Test func voiceOverTellsEachLimitsFieldFromTheOthers() {
    let said = SetUsageLimit.allCases.map { SetUsageWords.nameSaid($0).text }
    #expect(Set(said).count == said.count)
}

@Test func whatIsTypedIsReadAsTheActTakesIt() {
    #expect(SetUsageTyped("3", for: .dayCost) == .value(3_000_000))
    #expect(SetUsageTyped("$3.5", for: .runCost) == .value(3_500_000))
    #expect(SetUsageTyped(" 0.05 ", for: .dayCost) == .value(50_000))
    #expect(SetUsageTyped("1,000", for: .dayRuns) == .value(1_000))
    #expect(SetUsageTyped("20", for: .runSeconds) == .value(1_200))
    #expect(SetUsageTyped("10080", for: .runSeconds) == .value(604_800))
    #expect(SetUsageTyped("40", for: .runSteps) == .value(40))
    for limit in SetUsageLimit.allCases {
        #expect(SetUsageTyped("  ", for: limit) == .noLimit)
        for refused in ["0", "-1", "no", "1,00", "１", "10081", "99999999"] {
            #expect(SetUsageTyped(refused, for: limit) == .notAValue)
        }
    }
    for refused in ["$", "3.", ".5", "3.005", "10000.01"] {
        #expect(SetUsageTyped(refused, for: .dayCost) == .notAValue)
    }
    #expect(SetUsageTyped("1.5", for: .runSteps) == .notAValue)
}

@Test func whatAFieldShowsReadsBackAsTheSameLimit() {
    #expect(SetUsageTyped.shown(1_200_000_000, for: .dayCost) == "$1200.00")
    #expect(SetUsageTyped.shown(10_000, for: .dayRuns) == "10,000")
    #expect(SetUsageTyped.shown(90, for: .runSeconds) == "1.5")
    for (limit, value) in [
        (SetUsageLimit.dayCost, 10_000_000_000), (.dayRuns, 10_000), (.runSeconds, 604_800),
    ] {
        #expect(SetUsageTyped(SetUsageTyped.shown(value, for: limit), for: limit) == .value(value))
    }
}

/// The limits a sent line gives.
private func limits(in sent: [String: Json]) -> Json? {
    guard case .object(let params) = sent["params"] else { return nil }
    return params["limits"]
}

@MainActor @Test(.timeLimit(.minutes(1))) func aChangeLeavesTheOtherLimitsAsTheyStand() async {
    let rig = ActRig(capabilities: ["link", "usage"])
    let farEnd = await rig.link.connect()
    let presses = SetUsagePresses(acts: rig.runner)
    guard let shown = read(page()) else {
        Issue.record("not read")
        return
    }
    async let first: Void = presses.set(.runSteps, to: 40, over: shown)
    let sent = await sentCall(farEnd)
    #expect(sent["method"] == .string("usage.set_limits"))
    #expect(
        limits(in: sent)
            == .object([
                "day_cost": .int(3_000_000), "day_runs": .int(100), "run_seconds": .int(1_200),
                "run_steps": .int(40),
            ]))
    await farEnd.write(resultLine(callNumber(sent), UsageSetLimitsReturns(atPos: 4)))
    await first
    #expect(presses.limits?.state == .done)
    // The page still shows what it read before the first change: the second
    // must not undo it. Nil takes a limit away.
    async let second: Void = presses.set(.dayCost, to: nil, over: shown)
    let next = await sentCall(farEnd)
    #expect(
        limits(in: next)
            == .object([
                "day_runs": .int(100), "run_seconds": .int(1_200), "run_steps": .int(40),
            ]))
    await farEnd.write(resultLine(callNumber(next), UsageSetLimitsReturns(atPos: 5)))
    await second
    #expect(presses.pressedLast == .dayCost)
}

@Test func countsThatStartAgainAtMidnightSaySo() {
    // The service's next midnight in the owner's zone: 8:00 AM UTC.
    let midnight = Time(Date(timeIntervalSince1970: 1_796_976_000))
    let shown = read(page(.thisMacFirst, answer(someLimits, resetsAt: midnight)))
    #expect(shown?.runs.nearing?.resets == "Starts again at midnight")
}
