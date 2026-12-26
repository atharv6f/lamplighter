// "Start it again" on the band of the model on this Mac: it runs
// `model_start` for the model server's agent, and holds how the last press
// ended, for the band to say. A failure is the step's own, never a sign that
// the model is down: the agent is not there before the first install, or
// when the weights are not on this Mac.
// It starts only Lamplighter's own model server, so the band offers it for no
// other model.

import Observation

/// The model server's agent, as launchd knows it. The backend fixes it in its
/// code for the owner's own Lamplighter, never in the settings, and the trial
/// copy shares that server.
public let modelServerLabel = "local.lamplighter-handtest.model"

/// The press that starts the model on this Mac again.
@MainActor @Observable public final class ModelRestart {
    /// Whether a press is starting the model now.
    public private(set) var starting = false
    /// What the last press said when it did not start the model. Nil after
    /// one that did, and before any.
    public private(set) var failed: StepSaying?

    /// Nothing pressed yet.
    public init() {}

    /// Runs the step with the app's runner, as the source the band was drawn
    /// from. With no runner, as in a picture, nothing runs; a press while
    /// one is starting does nothing more.
    public func press(steps: StepRunner?, from source: StepSource) async {
        guard let steps, !starting else { return }
        starting = true
        failed = nil
        let outcome = await steps.run(
            .modelStart, [.launchdLabel(modelServerLabel)], from: source)
        failed = outcome.saying
        starting = false
    }
}
