// The page of the limits on a day and on one run, which the usage page opens.
// A limit of money is left out while only the model on this Mac works, which
// costs nothing.

import LinkRecords
import Words

/// The limits' page.
public enum UsageLimitsState: Sendable, Equatable {
    /// They are on their way.
    case loading
    /// They could not be read.
    case couldNotRead
    /// The limits.
    case read(UsageLimitsRead)
}

/// The page once the limits are read.
public struct UsageLimitsRead: Sendable, Equatable {
    /// The limits on a day.
    public let day: [SetUsageLimitRow]
    /// The limits on one run.
    public let run: [SetUsageLimitRow]
    /// Every limit as it stands, a left out one included.
    public let saved: UsageLimits
    /// Whether a limit may change now.
    public let change: MaySend
    /// The place in the event log the answer was read at.
    public let atPos: Pos

    /// How many of the limits on the page are set, on the usage page's row.
    public var set: AppWords {
        SetUsageWords.limitsSet((day + run).filter { !$0.shown.isEmpty }.count)
    }
}

/// One limit's row.
public struct SetUsageLimitRow: Sendable, Equatable {
    /// Which limit.
    public let limit: SetUsageLimit
    /// The limit as it is saved. Nil is no limit.
    public let value: Int?
    /// What its field holds. Empty is no limit.
    public let shown: String
    /// The limit in words: "$3.00", "20 min", "No limit".
    public let words: AppWords
}

/// The limits' page from the read, the models, and what may be sent.
public func usageLimitsState(
    _ limits: ReadState<UsageLimitsReturns>, models: ReadState<ModelListReturns>,
    change: MaySend
) -> UsageLimitsState {
    switch limits {
    case .notAsked, .loading: return .loading
    case .failed: return .couldNotRead
    case .loaded(let answer):
        var local = false
        if case .loaded(let models) = models { local = models.choice == .thisMacOnly }
        return .read(
            UsageLimitsRead(
                day: rows([.dayCost, .dayRuns], of: answer.limits, local: local),
                run: rows([.runCost, .runSeconds, .runSteps], of: answer.limits, local: local),
                saved: answer.limits, change: change, atPos: answer.atPos))
    }
}

private func rows(_ limits: [SetUsageLimit], of saved: UsageLimits, local: Bool)
    -> [SetUsageLimitRow]
{
    limits.filter { !(local && $0.isMoney) }.map {
        let value = saved.value(of: $0)
        return SetUsageLimitRow(
            limit: $0, value: value, shown: SetUsageTyped.shown(value, for: $0),
            words: SetUsageWords.limit(value, of: $0))
    }
}
