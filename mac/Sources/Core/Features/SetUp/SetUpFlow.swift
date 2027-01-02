// The welcome's one press: it writes the first settings with this Mac's zone,
// installs the service, and sends the watcher to look for it. The first
// settings keep all work on this Mac, so until the owner picks a model
// nothing is sent anywhere. The steps after it ask the service that now runs.
//
// The watcher says whether Lamplighter is set up, so a changed switch can
// neither skip nor replay this press. The switches only remember which of the
// steps after it are done.

import LinkRecords
import Observation
import Ports

/// The reason the first settings' step gives when settings are there
/// already.
private let alreadySetUp = "already_set_up"

/// The welcome's press and what became of it.
@MainActor @Observable public final class SetUpFlow {
    /// Whether a step is on its way, so the press waits.
    public private(set) var working = false
    /// Whether the owner let the app look for a model in this run, so a way back
    /// to that step shows what was found and does not ask again.
    public var mayLookForModels = false
    /// The last step that did not end well, for the screen to say so.
    public private(set) var failure: StepOutcome?

    /// The way through the steps after this one.
    public let way: SetUpWay

    @ObservationIgnored private let steps: StepRunner
    @ObservationIgnored private let clock: any Clock
    @ObservationIgnored private let setUpDone: @MainActor () -> Void

    /// The set-up of the main source. `clock` gives the zone name macOS gives
    /// this Mac, and `setUpDone` tells the watcher to look for the service
    /// again.
    public init(
        steps: StepRunner, way: SetUpWay, clock: any Clock,
        setUpDone: @escaping @MainActor () -> Void
    ) {
        self.steps = steps
        self.way = way
        self.clock = clock
        self.setUpDone = setUpDone
    }

    /// "Get started": the first settings, then the service, then the first
    /// of the steps that follow.
    public func getStarted() async {
        guard !working else { return }
        working = true
        defer { working = false }
        failure = nil
        guard await firstSettingsAreThere() else { return }
        guard endedWell(await steps.run(.serviceInstall, [], from: .setUp)) else { return }
        setUpDone()
        way.begin()
    }

    /// The service was installed and does not start: back to the welcome, which
    /// says so, and whose press installs it again.
    public func didNotStart() {
        failure = .failed(
            StepFailure(reason: StepReason.macDidNotStart, message: nil, ending: .stopped))
        way.startOver()
    }

    /// It started after all, later than the app waited for. Lamplighter is set up
    /// now, so a press on the welcome would be refused: the steps go on.
    public func startedLate() {
        guard !working else { return }
        failure = nil
        way.begin()
    }

    /// Writes the first settings, and says whether they are there. The step
    /// writes nothing over settings already there, which an earlier press
    /// whose install did not end well, or an earlier run of the app, left:
    /// it refuses, and those settings stand.
    private func firstSettingsAreThere() async -> Bool {
        let route = StepArgument.choice(RouteChoice.thisMacOnly.rawValue)
        let written = await steps.run(
            .setupSettings, [route, .zone(clock.zone())], from: .setUp)
        if case .failed(let refused) = written, refused.reason == alreadySetUp { return true }
        return endedWell(written)
    }

    /// Whether the step ended well, keeping its outcome when it did not.
    private func endedWell(_ outcome: StepOutcome) -> Bool {
        if case .done = outcome { return true }
        failure = outcome
        return false
    }
}
