// What the owner presses on the page of standing instructions: "Save".

import LinkRecords
import Observation

/// The page's press, kept while the page is open.
@MainActor @Observable public final class SetInstructionsPresses {
    /// The act that saves the instructions. None on a source that takes no act.
    public let saving: ActControl<InstructionsSaveParams, InstructionsSaveReturns>?

    /// The presses of a page drawn from a source with this act runner.
    public init(acts: ActRunner?) {
        saving = acts?.control(for: Calls.instructionsSave)
    }

    /// The owner saved the instructions as typed. `draftHash` is the draft the
    /// page drew, and `stillAsShown` whether the read still has it.
    public func save(
        _ typed: String, draftHash: Hash, stillAsShown: @escaping @MainActor () -> Bool
    ) async {
        await saving?.press(
            InstructionsSaveParams(text: typed, draftHash: draftHash), stillAsShown: stillAsShown)
    }
}
