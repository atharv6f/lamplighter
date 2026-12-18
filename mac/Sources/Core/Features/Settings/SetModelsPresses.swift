// What the owner presses on the models page: the switch "Use a paid model"
// and the choice of what does the work that is not private, both one act,
// `model.choose`, which the service may challenge when the choice sends
// more work to the paid model.

import LinkRecords
import Observation

/// The models page's presses, kept while the page is open.
@MainActor @Observable public final class SetModelsPresses {
    /// The act that changes the choice. None on a source that takes no act.
    public let choose: ActControl<ModelChooseParams, ModelChooseReturns>?

    /// The presses of a page drawn from a source with this act runner.
    public init(acts: ActRunner?) {
        choose = acts?.control(for: Calls.modelChoose)
    }

    /// The owner picked what does the work that is not private, with the
    /// models' mark as the page drew it.
    public func pick(
        _ choice: RouteChoice, shownRev: Rev, stillAsShown: @escaping @MainActor () -> Bool
    ) async {
        await choose?.press(
            ModelChooseParams(choice: choice, rev: shownRev), stillAsShown: stillAsShown)
    }

    /// The owner flipped "Use a paid model". Off keeps all work on the model
    /// on this Mac. On starts on the model on this Mac and moves up only
    /// when it struggles, as the set-up starts when both are there.
    public func usePaid(
        _ on: Bool, shownRev: Rev, stillAsShown: @escaping @MainActor () -> Bool
    ) async {
        await pick(
            on ? .thisMacFirst : .thisMacOnly, shownRev: shownRev, stillAsShown: stillAsShown)
    }

    /// The owner pressed the confirming control of the choice's card.
    public func confirm() async {
        await choose?.pressConfirming()
    }
}
