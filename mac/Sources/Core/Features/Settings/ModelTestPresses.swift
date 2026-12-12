// What the owner presses on "Try another model": the model picked, the
// control that starts the comparison, and "Stop" while it runs. What the
// comparison saved so far stays when it is stopped.

import LinkRecords
import Observation

/// The page's presses, kept while the page is open.
@MainActor @Observable public final class ModelTestPresses {
    /// The model the owner picked, by name: nil until the owner picks one.
    public var picked: String?
    /// The act that starts a comparison. None on a source that takes no act.
    public let compare: ActControl<ModelCompareParams, ModelCompareReturns>?
    /// The act that stops it.
    public let cancel: ActControl<OperationCancelParams, OperationCancelReturns>?

    /// The presses of a page drawn from a source with this act runner.
    public init(acts: ActRunner?) {
        compare = acts?.control(for: Calls.modelCompare)
        cancel = acts?.control(for: Calls.operationCancel)
    }

    /// The owner pressed the control that compares the model with the one
    /// in use.
    public func start(_ model: String) async {
        await compare?.press(ModelCompareParams(model: model))
    }

    /// The owner pressed "Stop" on the comparison this page started.
    public func stop() async {
        guard let started = compare?.result?.operation.id else { return }
        await cancel?.press(OperationCancelParams(operation: started))
    }
}
