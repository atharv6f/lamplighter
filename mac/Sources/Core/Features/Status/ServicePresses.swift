// "Restart" and "Stop" at the foot of the status page. Each runs its step as
// the source the page was drawn from, one at a time, and holds how the last
// press ended for the page to say. What the service does next is not held
// here: the watcher sees it stop or come back, and the shell follows.

import Observation
import Words

/// A press at the foot of the status page.
public enum ServicePress: Sendable, Hashable {
    /// "Restart": `service_restart`.
    case restart
    /// "Stop": `service_stop`.
    case stop

    /// The step the press runs.
    var step: Step {
        switch self {
        case .restart: .serviceRestart
        case .stop: .serviceStop
        }
    }

    /// Whether a page drawn from the source draws the press: only the main
    /// source's may run the step, so the reader's and the trial's shells
    /// leave it out.
    public func isDrawn(from source: StepSource) -> Bool {
        step.mayRun(from: source, notSetUp: false)
    }

    /// The press's own words.
    public var words: AppWords {
        switch self {
        case .restart: StatusWords.restart
        case .stop: StatusWords.stop
        }
    }

    /// What the page says when the step did not do its work.
    public var didNotWork: AppWords {
        switch self {
        case .restart: StatusWords.didNotRestart
        case .stop: StatusWords.didNotStop
        }
    }
}

/// A press whose step did not do its work, and what the step said.
public struct ServicePressFailure: Sendable, Equatable {
    /// Which press.
    public let press: ServicePress
    /// The step's message, or the app's words for how it ended.
    public let saying: StepSaying
}

/// The two presses at the foot of the status page.
@MainActor @Observable public final class ServicePresses {
    /// The press whose step runs now, if any. Both are disabled while one
    /// runs, so a stop never races a restart.
    public private(set) var running: ServicePress?
    /// How the last press ended when its step did not do its work. Nil after
    /// one that did, and before any.
    public private(set) var failed: ServicePressFailure?

    /// Nothing pressed yet.
    public init() {}

    /// Runs the press's step with the app's runner, as the source the page
    /// was drawn from. With no runner, as in a picture, nothing runs; a press
    /// while one runs does nothing more.
    public func press(_ press: ServicePress, steps: StepRunner?, from source: StepSource) async {
        guard let steps, running == nil else { return }
        running = press
        failed = nil
        let outcome = await steps.run(press.step, from: source)
        failed = outcome.saying.map { ServicePressFailure(press: press, saying: $0) }
        running = nil
    }
}
