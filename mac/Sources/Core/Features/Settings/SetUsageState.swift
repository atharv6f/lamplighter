// The usage page as one value: what the days picked cost or took, a bar for
// each day, and what of it took the most. Work of only the models on this Mac
// costs nothing, so then the page counts time and shows no money.

import Foundation
import LinkRecords
import Words

/// The usage page.
public enum SetUsageState: Sendable, Equatable {
    /// It is on its way.
    case loading
    /// It could not be read.
    case couldNotRead
    /// What was used.
    case read(SetUsageRead)
}

/// The page once the usage is read.
public struct SetUsageRead: Sendable, Equatable {
    /// The owner's day, which no pick goes past.
    public let today: Date
    /// The days the total and the list are of.
    public let days: UsageDays
    /// Their name: "Last 7 days".
    public let daysName: AppWords
    /// Whether later days can be shown.
    public let canGoLater: Bool
    /// What they cost, or how long the work took where no money is shown.
    public let total: AppWords
    /// Beside it: "5 h 49 min of work".
    public let totalNote: AppWords
    /// A bar for each day, or for each month of a longer time.
    public let bars: [UsageBar]
    /// "Show all 7 days", while one bar is picked.
    public let showEveryBar: AppWords?
    /// Whether the rows say what they cost.
    public let showsMoney: Bool
    /// The rows shown now.
    public let rows: [UsageListRow]
    /// "Show all 12", while rows are left out.
    public let showEveryRow: AppWords?
}

/// One bar.
public struct UsageBar: Sendable, Equatable {
    /// The day it is of, or the days of its month.
    public let days: UsageDays
    /// Its name under it.
    public let name: AppWords
    /// What VoiceOver and the pointer are told: "Jan 5, $0.35, 59 min". With
    /// no money on the page, none is said either.
    public let said: AppWords
    /// Its height against the highest, from 0 to 1.
    public let height: Double
    /// Whether another bar is picked and this one isn't.
    public let isPale: Bool
}

/// The bars' own rules.
enum UsageBars {
    /// The most days drawn a bar each. A longer time has a bar a month.
    static let mostDays = 31
}

/// One row of the page's list.
public struct UsageListRow: Sendable, Equatable {
    /// What it is of.
    public let thing: UsageKept
    /// What it cost.
    public let cost: AppWords
    /// How long the work took.
    public let time: AppWords
    /// What pressing it does.
    public let opens: UsageRowOpens
}

/// What pressing a row does.
public enum UsageRowOpens: Sendable, Equatable {
    /// Opens the chat with its details, or the job.
    case page(Route)
    /// Counts only this folder or model.
    case only
    /// Nothing.
    case nothing
}

/// What the usage page is built from.
public struct SetUsageInputs: Sendable {
    /// What was picked.
    public let choice: UsageChoice
    /// The answer to `choice.barsRead`.
    public let bars: ReadState<UsageViewReturns>
    /// The answer to `choice.listRead`.
    public let list: ReadState<UsageViewReturns>
    /// The models, as the base read holds them: they say whether only the
    /// model on this Mac does the work.
    public let models: ReadState<ModelListReturns>

    /// Gathers the inputs.
    public init(
        choice: UsageChoice, bars: ReadState<UsageViewReturns>,
        list: ReadState<UsageViewReturns>, models: ReadState<ModelListReturns>
    ) {
        self.choice = choice
        self.bars = bars
        self.list = list
        self.models = models
    }
}

/// The usage page from its inputs.
public func setUsageState(_ inputs: SetUsageInputs) -> SetUsageState {
    switch (inputs.bars, inputs.list) {
    case (.failed, _), (_, .failed): return .couldNotRead
    case (.loaded(let bars), .loaded(let list)):
        guard let span = UsageDays(bars.first, bars.last),
            let days = UsageDays(list.first, list.last), let today = dayStart(list.today)
        else { return .couldNotRead }
        return .read(
            read(inputs, bars: (span, bars), list: (days, list), today: today))
    default: return .loading
    }
}

/// How many rows the list shows before "Show all".
private let firstRows = 5

private func read(
    _ inputs: SetUsageInputs, bars: (days: UsageDays, answer: UsageViewReturns),
    list: (days: UsageDays, answer: UsageViewReturns), today: Date
) -> SetUsageRead {
    let total = list.answer.total
    let showsMoney = !onlyThisMac(inputs.models, bars.answer.total)
    let rows = list.answer.rows(of: inputs.choice.list)
    let shown = inputs.choice.wholeList ? rows : Array(rows.prefix(firstRows))
    return SetUsageRead(
        today: today, days: list.days, daysName: list.days.name(today: today),
        canGoLater: list.days.last < today,
        total: showsMoney ? UseWords.cost(total) : UseWords.time(ms: total.workMs),
        totalNote: showsMoney
            ? SetUsageWords.ofWork(UseWords.time(ms: total.workMs)) : SetUsageWords.workHere,
        bars: drawn(
            bars.days, bars.answer, picked: inputs.choice.picked, showsMoney: showsMoney,
            today: today),
        showEveryBar: inputs.choice.picked == nil
            ? nil : SetUsageWords.showEveryDay(bars.days.count),
        showsMoney: showsMoney, rows: shown.map(row),
        showEveryRow: rows.count > shown.count ? SetUsageWords.showAll(rows.count) : nil)
}

/// Whether there is no money to show: only the model on this Mac is chosen,
/// and no paid one worked in these days.
private func onlyThisMac(_ models: ReadState<ModelListReturns>, _ total: UseAmount) -> Bool {
    guard case .loaded(let models) = models else { return false }
    return models.choice == .thisMacOnly && total.cost == 0 && total.unpricedCalls == 0
}

extension UsageViewReturns {
    fileprivate func rows(of list: UsageList) -> [UseRow] {
        switch list {
        case .things: things
        case .folders: folders
        case .models: models
        }
    }
}

private func drawn(
    _ days: UsageDays, _ answer: UsageViewReturns, picked: Date?, showsMoney: Bool, today: Date
) -> [UsageBar] {
    let inDays = days.count <= UsageBars.mostDays
    let each = inDays ? days.each.map { UsageDays($0, $0) } : days.months
    let took = each.map { some in
        sum(answer.days.filter { dayStart($0.day).map(some.holds) ?? false }.map(\.took))
    }
    // Where every bar would be empty for want of money, they are of time.
    let sizes = took.map { answer.total.cost > 0 ? $0.cost : $0.workMs }
    let most = max(sizes.max() ?? 0, 1)
    return each.indices.map { index in
        let some = each[index]
        let name = inDays ? some.first.shortWords : some.name(today: today)
        let time = UseWords.time(ms: took[index].workMs)
        return UsageBar(
            days: some, name: barName(some, of: each.count, inDays: inDays, today: today),
            said: AppWords.joined(
                showsMoney ? [name, UseWords.cost(took[index]), time] : [name, time],
                separator: ", "),
            height: Double(sizes[index]) / Double(most),
            isPale: picked.map { !some.holds($0) } ?? false)
    }
}

/// A bar's name: the day of the week among a few days, the day's number among
/// more, and the month's name for a month. Among more months than a year has,
/// only each January is named, by its year, so the names have room.
private func barName(_ days: UsageDays, of count: Int, inDays: Bool, today: Date) -> AppWords {
    if !inDays {
        let month = days.first.part(.month)
        guard count > 12 else { return shortMonth(month) }
        return month == 1 ? AppWords(days.first.part(.year)) : ""
    }
    if days.first == today { return SetUsageWords.today }
    return count <= 7 ? days.first.weekdayWords : AppWords(days.first.part(.day))
}

private func sum(_ amounts: [UseAmount]) -> UseAmount {
    UseAmount(
        cost: amounts.reduce(0) { $0 + $1.cost },
        unpricedCalls: amounts.reduce(0) { $0 + $1.unpricedCalls },
        workMs: amounts.reduce(0) { $0 + $1.workMs })
}

private func row(_ row: UseRow) -> UsageListRow {
    UsageListRow(
        thing: usageKept(row), cost: UseWords.cost(row.took),
        time: UseWords.time(ms: row.took.workMs), opens: opens(row.key))
}

/// A row as a thing the page can count by itself.
func usageKept(_ row: UseRow) -> UsageKept {
    let name = row.name.flatMap { $0.text.isEmpty ? nil : UsageThingName.text($0) }
    return UsageKept(key: row.key, name: name ?? .words(SetUsageWords.name(row.key.kind)))
}

private func opens(_ key: UseKey) -> UsageRowOpens {
    switch (key.kind, key.id) {
    case (.chat, let id?): .page(.chatDetails(SessionId(rawValue: id)))
    case (.job, let id?): .page(.job(JobId(rawValue: id)))
    case (.folder, _), (.noFolder, _), (.jobs, _), (.model, _): .only
    default: .nothing
    }
}
