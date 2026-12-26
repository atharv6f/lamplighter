// The usage page as one value: today against the day's limits, the last
// seven days' cost, where today's money went by model, and the limits. With
// only the model on this Mac chosen it is "SetUsageLocal": the money is
// taken out, not greyed out, since a call with no price is never $0.00.

import Foundation
import LinkRecords
import Words

/// The usage page.
public struct SetUsageState: Sendable, Equatable {
    /// Whether only the model on this Mac does the work: the page with no
    /// money.
    public let local: Bool
    /// What the read gave.
    public let shown: SetUsageShown
}

/// The usage, as the read has it.
public enum SetUsageShown: Sendable, Equatable {
    /// It is on its way.
    case loading
    /// It could not be read.
    case couldNotRead
    /// The usage and the limits.
    case read(SetUsageRead)
}

/// The page once the usage is read.
public struct SetUsageRead: Sendable, Equatable {
    /// Today's spend. Nil on the page with no money.
    public let spend: SetUsageMeter?
    /// Today's runs.
    public let runs: SetUsageMeter
    /// Today's calls with no price, which are in no sum, while there are
    /// some.
    public let unpricedToday: AppWords?
    /// The days, oldest first, today last. Empty on the page with no money.
    public let week: [SetUsageDay]
    /// The days' cost together.
    public let weekTotal: AppWords
    /// Where today's money went, by model, most first.
    public let byModel: [SetUsageModelCost]
    /// How many runs moved up to a paid model in these days, while some did.
    public let movedUp: AppWords?
    /// The limits and what may change them.
    public let limits: SetUsageLimits
    /// The place in the event log the answer was read at.
    public let atPos: Pos
}

/// One count: "$0.40 today", or "$0.40 of $3.00 today" with a limit.
public struct SetUsageMeter: Sendable, Equatable {
    /// The count so far.
    public let count: AppWords
    /// What it counts, "of" the limit where there is one.
    public let of: AppWords
    /// How near the limit it is. Nil with no limit.
    public let nearing: SetUsageNearing?
}

/// How near a count is to its limit.
public struct SetUsageNearing: Sendable, Equatable {
    /// How far the bar is filled, from 0 to 1.
    public let share: Double
    /// "Starts again at" the time the count starts again.
    public let resets: AppWords
}

/// One day's bar.
public struct SetUsageDay: Sendable, Equatable {
    /// "Today", or the day of the week, or the day as the service wrote it
    /// when it does not read as a date.
    public let label: ShownValue
    /// Its cost, or "no price" for a day of calls that had none.
    public let cost: AppWords
    /// The bar's height against the day that cost most, from 0 to 1.
    public let height: Double
    /// Whether it is today, drawn darker.
    public let isToday: Bool
}

/// One model's part of today's money.
public struct SetUsageModelCost: Sendable, Equatable {
    /// The model's plain name, or its name in the settings when they give
    /// none.
    public let model: RecordText
    /// What its priced calls cost today.
    public let cost: AppWords
}

/// The limits' two groups.
public struct SetUsageLimits: Sendable, Equatable {
    /// The limits on a day. The money is left out on the page with no money.
    public let day: [SetUsageLimitRow]
    /// The limits on one run, the money left out likewise.
    public let run: [SetUsageLimitRow]
    /// Every limit as it stands, a left out one included.
    public let saved: UsageLimits
    /// Whether a limit may change now.
    public let change: MaySend
}

/// One limit's row.
public struct SetUsageLimitRow: Sendable, Equatable {
    /// Which limit.
    public let limit: SetUsageLimit
    /// What its field shows. Empty is no limit.
    public let shown: String
}

/// What the usage page is built from beyond its presses.
public struct SetUsageInputs: Sendable {
    /// The main source's state.
    public let state: WatcherState
    /// The usage.
    public let usage: ReadState<UsageGetReturns>
    /// The models, as the base read holds them: they say whether only the
    /// model on this Mac does the work.
    public let models: ReadState<ModelListReturns>
    /// What the last hello of the source said it offers.
    public let facts: LinkFacts?
    /// The zone times are drawn in.
    public let zone: DrawingZone

    /// Gathers the inputs.
    public init(
        state: WatcherState, usage: ReadState<UsageGetReturns>,
        models: ReadState<ModelListReturns>, facts: LinkFacts?, zone: DrawingZone
    ) {
        self.state = state
        self.usage = usage
        self.models = models
        self.facts = facts
        self.zone = zone
    }
}

/// The usage page from its inputs.
public func setUsageState(_ inputs: SetUsageInputs) -> SetUsageState {
    let local: Bool
    if case .loaded(let models) = inputs.models {
        local = models.choice == .thisMacOnly
    } else {
        local = false
    }
    switch inputs.usage {
    case .notAsked, .loading: return SetUsageState(local: local, shown: .loading)
    case .failed: return SetUsageState(local: local, shown: .couldNotRead)
    case .loaded(let answer):
        let limits = SetUsageLimits(
            day: rows([.dayCost, .dayRuns], of: answer.limits, local: local),
            run: rows([.runCost, .runSeconds, .runSteps], of: answer.limits, local: local),
            saved: answer.limits,
            change: inputs.state.maySend(Calls.usageSetLimits.row, offered: inputs.facts))
        return SetUsageState(
            local: local, shown: .read(read(answer, local: local, limits, inputs)))
    }
}

private func rows(_ limits: [SetUsageLimit], of saved: UsageLimits, local: Bool)
    -> [SetUsageLimitRow]
{
    limits.filter { !(local && $0.isMoney) }.map {
        SetUsageLimitRow(
            limit: $0, shown: SetUsageTyped.shown(saved.value(of: $0), for: $0))
    }
}

private func read(
    _ answer: UsageGetReturns, local: Bool, _ limits: SetUsageLimits, _ inputs: SetUsageInputs
) -> SetUsageRead {
    let today = answer.today
    let resets = SetUsageWords.resets(
        // The service gives the next midnight of the zone it counts in.
        clockTimeOrMidnight(today.resetsAt.date, in: inputs.zone))
    let moved = answer.moveUps.values.reduce(0, +)
    return SetUsageRead(
        spend: local
            ? nil
            : SetUsageMeter(
                count: moneyWords(today.spent), of: SetUsageWords.ofSpend(today.cap),
                nearing: nearing(today.spent, today.cap, resets: resets)),
        runs: SetUsageMeter(
            count: countWords(today.runs), of: SetUsageWords.ofRuns(today.capRuns),
            nearing: nearing(today.runs, today.capRuns, resets: resets)),
        unpricedToday: today.unpricedCalls > 0
            ? SetUsageWords.unpriced(today.unpricedCalls) : nil,
        week: local ? [] : week(answer.days, today: today.day),
        weekTotal: moneyWords(answer.days.reduce(0) { $0 + $1.cost }),
        byModel: local ? [] : byModel(answer.days.first { $0.day == today.day }, inputs.models),
        movedUp: !local && moved > 0 ? SetUsageWords.movedUp(moved) : nil,
        limits: limits, atPos: answer.atPos)
}

/// How near a count is to its limit, its bar never past full.
private func nearing(_ count: Int, _ limit: Int?, resets: AppWords) -> SetUsageNearing? {
    guard let limit, limit > 0 else { return nil }
    return SetUsageNearing(share: min(1, Double(count) / Double(limit)), resets: resets)
}

private func week(_ days: [DayCost], today: Day) -> [SetUsageDay] {
    let most = days.map(\.cost).max() ?? 0
    return days.reversed().map { day in
        SetUsageDay(
            label: day.day == today ? .words(SetUsageWords.today) : weekday(of: day.day),
            cost: day.cost == 0 && day.unpricedCalls > 0 ? moneyWords(nil) : moneyWords(day.cost),
            height: most > 0 ? Double(day.cost) / Double(most) : 0,
            isToday: day.day == today)
    }
}

private func byModel(_ today: DayCost?, _ models: ReadState<ModelListReturns>)
    -> [SetUsageModelCost]
{
    guard let today else { return [] }
    return today.byModel.sorted { ($1.value, $0.key) < ($0.value, $1.key) }.map {
        SetUsageModelCost(
            model: modelShown(named: $0.key, in: models), cost: moneyWords($0.value))
    }
}

/// The short day of the week of a day the service wrote as "2026-12-09".
/// A day that does not read as a date is drawn as the service wrote it.
private func weekday(of day: Day) -> ShownValue {
    guard let start = dayStart(day) else {
        return .notKnown(RecordText(day.rawValue, look: .mono))
    }
    var calendar = Calendar(identifier: .gregorian)
    calendar.timeZone = TimeZone(identifier: "UTC") ?? calendar.timeZone
    // The calendar counts Sunday as 1.
    let week: [Weekday] = [.sun, .mon, .tue, .wed, .thu, .fri, .sat]
    return SharedWords.weekday.shown(week[calendar.component(.weekday, from: start) - 1])
}
