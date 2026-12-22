// What the owner presses on the usage page: a new day's cap on spend or on
// runs, or new limits for one run. Each is one act, `usage.set_caps`. The
// service decides what it takes: raising a cap adds power and comes back
// as a challenge whose card the page draws; lowering one ends at once. The
// page draws what came back by the limit pressed last, so a refusal stands
// beside the field that was changed.

import LinkRecords
import Observation

/// The usage page's presses, kept while the page is open.
@MainActor @Observable public final class SetUsagePresses {
    /// The act that changes a cap or a limit. None on a source that takes
    /// no act.
    public let caps: ActControl<UsageSetCapsParams, UsageSetCapsReturns>?
    /// The limit the owner changed last. Nil until they change one.
    public private(set) var pressedLast: SetUsageLimit?

    /// The presses of a page drawn from a source with this act runner.
    public init(acts: ActRunner?) {
        caps = acts?.control(for: Calls.usageSetCaps)
    }

    /// The owner set "Spend in a day".
    public func setDayCost(_ cap: Money) async {
        pressedLast = .dayCost
        await caps?.press(UsageSetCapsParams(dayCost: cap))
    }

    /// The owner set "Runs in a day".
    public func setDayRuns(_ cap: Int) async {
        pressedLast = .dayRuns
        await caps?.press(UsageSetCapsParams(dayRuns: cap))
    }

    /// The owner changed the limits of one run.
    public func setRunLimits(_ limits: RunLimits) async {
        pressedLast = .oneRun
        await caps?.press(UsageSetCapsParams(runLimits: limits))
    }

    /// The owner pressed the confirming control of the change's card.
    public func confirm() async {
        await caps?.pressConfirming()
    }
}

/// A limit on the usage page.
public enum SetUsageLimit: Sendable, Equatable {
    /// "Spend in a day".
    case dayCost
    /// "Runs in a day".
    case dayRuns
    /// "One run".
    case oneRun
}
