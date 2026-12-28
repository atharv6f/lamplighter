// What the owner presses under a run that got no answer: ask again, or let
// another model answer, which the chat is given first.

import LinkRecords
import Observation

/// The presses under a run of one chat that got no answer.
@MainActor @Observable public final class AfterNoAnswer {
    /// The act that asks for an answer again. None on a source that takes no
    /// act.
    public let again: ActControl<RunAgainParams, RunAgainReturns>?
    /// The chat's model, which another takes the place of.
    @ObservationIgnored private let model: ChatModel

    /// The presses of a chat with this model, drawn from a source with this
    /// act runner.
    init(acts: ActRunner?, model: ChatModel) {
        self.model = model
        again = acts?.control(for: Calls.runAgain)
    }

    /// The owner pressed "Use" another model under a run. For a paid one the
    /// line over it said that the chat is sent out, so no card asks. The answer
    /// is asked for again only once the chat has the model: before that it
    /// would go to the same one.
    public func use(_ other: OtherModel, for run: RunId) async {
        await model.give(other)
        guard model.set?.state == .done else { return }
        await askAgain(run)
    }

    /// The owner pressed "Try again" under a run that got no answer.
    public func askAgain(_ run: RunId) async {
        await again?.press(RunAgainParams(run: run))
    }

    /// The owner left the chat.
    public func leave() {
        again?.leave()
    }
}
