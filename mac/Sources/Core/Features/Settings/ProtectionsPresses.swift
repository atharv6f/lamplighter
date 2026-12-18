// What the owner presses on "How you are protected": "Run a drill", which
// starts a drill on the trial copy as work the page follows.

import LinkRecords
import Observation

/// The presses of "How you are protected", kept while the page is open.
@MainActor @Observable public final class ProtectionsPresses {
    /// The act that starts a drill. None on a source that takes no act.
    public let drill: ActControl<ProtectionDrillParams, ProtectionDrillReturns>?

    /// The presses of a page drawn from a source with this act runner.
    public init(acts: ActRunner?) {
        drill = acts?.control(for: Calls.protectionDrill)
    }

    /// The owner pressed "Run a drill".
    public func startDrill() async {
        await drill?.press(ProtectionDrillParams())
    }

    /// The owner pressed the confirming control of the drill's card.
    public func confirm() async {
        await drill?.pressConfirming()
    }
}
