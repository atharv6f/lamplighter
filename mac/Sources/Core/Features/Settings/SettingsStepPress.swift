// A settings control that runs a Mac step: the press, a card in the page
// that asks for a second press where the step cuts work or removes
// something, then the run and how it ended. A step acts on the owner's
// install, never through the link, so the source that drew the control
// decides whether it is drawn at all.

import LinkRecords
import Observation

/// Where a step's control is.
public enum SettingsStepStage: Sendable, Equatable {
    /// Nothing was pressed, or the last run's ending was put away.
    case atRest
    /// The first press showed the card, which waits for its second press.
    case asking
    /// The step runs.
    case running
    /// The step ended so.
    case ended(StepOutcome)
}

extension SettingsStepStage {
    /// Whether the step ended well and its result says yes to this field.
    func done(_ field: String) -> Bool {
        if case .ended(.done(let fields)) = self { return fields[field] == .bool(true) }
        return false
    }
}

/// A control that runs a step, as a page's state holds it.
public enum SettingsStepControl: Sendable, Equatable {
    /// Not drawn: the source that drew the page may not run the step.
    case leftOut
    /// Drawn, at this stage.
    case drawn(SettingsStepStage)
}

extension SettingsStepControl {
    /// Whether the control's card is open and waits for its second press:
    /// the page brings the card into view, since it is drawn under the
    /// group and can sit below the window's bottom.
    public var isAsking: Bool {
        self == .drawn(.asking)
    }

    /// Whether an update put a new app in the place of the one that is open,
    /// which is the old one until it is opened again.
    public var newAppIsIn: Bool {
        if case .drawn(let stage) = self { return stage.done("new_app") }
        return false
    }
}

extension SettingsStepPress {
    /// The control as drawn from a source, in the main source's state:
    /// left out where that source may not run the step, or this app has none.
    public func control(_ state: WatcherState) -> SettingsStepControl {
        guard steps?.has(step) ?? true else { return .leftOut }
        return step.mayRun(from: source, notSetUp: state.isNotSetUp) ? .drawn(stage) : .leftOut
    }
}

extension WatcherState {
    /// Whether Lamplighter is not set up.
    var isNotSetUp: Bool {
        if case .notSetUp = self { return true }
        return false
    }
}

/// One step a settings page runs, and where its control is.
@MainActor @Observable public final class SettingsStepPress {
    /// Where the control is.
    public private(set) var stage: SettingsStepStage = .atRest
    @ObservationIgnored private let step: Step
    @ObservationIgnored private let steps: StepRunner?
    @ObservationIgnored private let source: StepSource
    @ObservationIgnored private var running: LongStep?

    /// The control for a step, run by `steps` as drawn from `source`. With no
    /// runner, as in a picture, a press does nothing.
    public init(_ step: Step, steps: StepRunner?, from source: StepSource) {
        self.step = step
        self.steps = steps
        self.source = source
    }

    /// The first press of a control behind a card: the card asks for the
    /// second.
    public func ask() {
        guard stage != .running else { return }
        stage = .asking
    }

    /// The card's other control: nothing runs.
    public func cancel() {
        guard stage == .asking else { return }
        stage = .atRest
    }

    /// The card's second press: the step runs with its arguments, and only
    /// from the card. Returns once the step ended.
    public func confirm(_ arguments: [StepArgument] = []) async {
        guard stage == .asking else { return }
        await runNow(arguments, secret: nil)
    }

    /// The press of a control that runs its step with no card. The secret,
    /// when one is given, is cleared whether the step ran or not. Returns
    /// once the step ended.
    public func run(_ arguments: [StepArgument], secret: SecretHolder? = nil) async {
        await runNow(arguments, secret: secret)
    }

    private func runNow(_ arguments: [StepArgument], secret: SecretHolder?) async {
        guard stage != .running, let steps else {
            secret?.clear()
            return
        }
        stage = .running
        switch step.form {
        case .short:
            stage = .ended(await steps.run(step, arguments, secret: secret, from: source))
        case .long:
            secret?.clear()
            stage = .ended(await runLong(steps, arguments))
        }
    }

    /// The owner pressed "Stop" on a step that runs long.
    public func stop() async {
        await running?.stop()
    }

    /// A step that runs long gives its result as the last line with `ok`.
    private func runLong(_ steps: StepRunner, _ arguments: [StepArgument]) async -> StepOutcome {
        switch await steps.start(step, arguments, from: source) {
        case .notRun(let refusal):
            return .notRun(refusal)
        case .running(let long):
            running = long
            defer { running = nil }
            return await long.untilEnded()
        }
    }
}
