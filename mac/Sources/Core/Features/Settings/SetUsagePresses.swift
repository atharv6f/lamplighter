// What the owner presses on the limits' page: a limit set, changed or taken
// away. Each is one act, `usage.set_limits`, which gives every limit as it
// shall be, so the others go along as they stand. The page draws what came
// back by the limit pressed last, so a refusal stands beside its field.

import LinkRecords
import Observation

/// The limits' page's presses, kept while the page is open.
@MainActor @Observable public final class SetUsagePresses {
    /// The act that sets the limits. None on a source that takes no act.
    public let limits: ActControl<UsageSetLimitsParams, UsageSetLimitsReturns>?
    /// The limit the owner changed last. Nil until they change one.
    public private(set) var pressedLast: SetUsageLimit?
    /// The limits as the last act set them, kept for a second change made
    /// before the page has read the first one back.
    @ObservationIgnored private var sent: UsageLimits?

    /// The presses of a page drawn from a source with this act runner.
    public init(acts: ActRunner?) {
        limits = acts?.control(for: Calls.usageSetLimits)
    }

    /// The owner set a limit, or took it away with nil. `read` is what the
    /// page shows.
    public func set(_ limit: SetUsageLimit, to value: Int?, over read: UsageLimitsRead) async {
        pressedLast = limit
        let next = newest(over: read).with(limit, value)
        await limits?.press(UsageSetLimitsParams(limits: next))
        if limits?.state == .done { sent = next }
    }

    private func newest(over read: UsageLimitsRead) -> UsageLimits {
        guard let sent, let done = limits?.result, done.atPos > read.atPos else {
            return read.saved
        }
        return sent
    }
}

/// A limit on the usage of a day or a run.
public enum SetUsageLimit: Sendable, Equatable, CaseIterable {
    /// The most to spend in a day.
    case dayCost
    /// The most runs in a day.
    case dayRuns
    /// The most one run may spend.
    case runCost
    /// The longest one run may work.
    case runSeconds
    /// The most calls to the model in one run.
    case runSteps

    /// Whether it is about money, which only a paid model costs.
    public var isMoney: Bool { self == .dayCost || self == .runCost }
}

extension UsageLimits {
    /// One of the limits. Nil is no limit.
    func value(of limit: SetUsageLimit) -> Int? {
        switch limit {
        case .dayCost: dayCost
        case .dayRuns: dayRuns
        case .runCost: runCost
        case .runSeconds: runSeconds
        case .runSteps: runSteps
        }
    }

    /// The same limits with one of them changed.
    func with(_ limit: SetUsageLimit, _ value: Int?) -> UsageLimits {
        UsageLimits(
            dayCost: limit == .dayCost ? value : dayCost,
            dayRuns: limit == .dayRuns ? value : dayRuns,
            runCost: limit == .runCost ? value : runCost,
            runSeconds: limit == .runSeconds ? value : runSeconds,
            runSteps: limit == .runSteps ? value : runSteps)
    }
}
