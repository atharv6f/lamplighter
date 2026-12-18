// What the owner presses on the usage page: a new day's cap on spend or on
// runs, or new limits for one run. Each is one act, `usage.set_caps`. The
// service decides what it takes: raising a cap adds power and comes back
// as a challenge whose card the page draws; lowering one ends at once.

import LinkRecords
import Observation

/// The usage page's presses, kept while the page is open.
@MainActor @Observable public final class SetUsagePresses {
    /// The act that changes a cap or a limit. None on a source that takes
    /// no act.
    public let caps: ActControl<UsageSetCapsParams, UsageSetCapsReturns>?

    /// The presses of a page drawn from a source with this act runner.
    public init(acts: ActRunner?) {
        caps = acts?.control(for: Calls.usageSetCaps)
    }

    /// The owner set "Spend in a day".
    public func setDayCost(_ cap: Money) async {
        await caps?.press(UsageSetCapsParams(dayCost: cap))
    }

    /// The owner set "Runs in a day".
    public func setDayRuns(_ cap: Int) async {
        await caps?.press(UsageSetCapsParams(dayRuns: cap))
    }

    /// The owner changed the limits of one run.
    public func setRunLimits(_ limits: RunLimits) async {
        await caps?.press(UsageSetCapsParams(runLimits: limits))
    }

    /// The owner pressed the confirming control of the change's card.
    public func confirm() async {
        await caps?.pressConfirming()
    }
}
