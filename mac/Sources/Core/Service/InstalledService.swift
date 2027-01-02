// The service inside the installed app. macOS lets only the app itself start
// and stop an agent it carries, so the steps that do it in a checkout through
// the `lamplighter` command are done here instead.

import Observation
import Ports
import Words

/// Starts and stops the service the app carries, and starts it again when it is
/// missing.
@MainActor @Observable public final class InstalledService {
    /// Whether the owner turned it off in System Settings while the app needs
    /// it. Only they can turn it on again.
    public private(set) var isTurnedOff = false

    @ObservationIgnored private let agent: any BackgroundService
    @ObservationIgnored private let settings: any AppSettings
    @ObservationIgnored private let clock: any Clock
    /// Whether the app is being replaced, so the service must stay out.
    @ObservationIgnored private var heldBack = false

    /// How long to wait before each new try, in seconds. macOS can refuse for a
    /// moment after the app was replaced.
    private static let waits = [0.5, 1, 2]

    /// The service `agent` runs. Whether it should run is kept in `settings`.
    public init(agent: any BackgroundService, settings: any AppSettings, clock: any Clock) {
        self.agent = agent
        self.settings = settings
        self.clock = clock
    }

    /// Runs a step that starts or stops the service. Nil for any other step.
    func run(_ step: Step) async -> StepOutcome? {
        switch step {
        case .serviceInstall, .serviceStart:
            settings.set(.serviceRuns, to: true)
            // It is asked for because nothing runs. An agent that macOS holds and
            // doesn't run starts only once it is given again.
            if await agent.state() == .on { _ = await agent.turnOff() }
            return await start()
        case .serviceStop, .serviceUninstall:
            settings.set(.serviceRuns, to: false)
            return await stop()
        default: return nil
        }
    }

    /// Starts the service again when it should run and macOS doesn't run it, and
    /// sees whether the owner turned it off. The app asks as it opens, since an
    /// update or a move takes the service out, and each time it comes to the
    /// front, since the owner may come from System Settings.
    public func look() async {
        guard !heldBack else { return }
        guard settings.value(of: .serviceRuns) else {
            isTurnedOff = false
            return
        }
        let state = await agent.state()
        isTurnedOff = state == .turnedOffInSettings
        if state == .off || state == .ofAnotherVersion { _ = await start() }
    }

    /// Takes the service out until `holdBackIsOver`, for the time the app is
    /// being replaced: macOS ends a service whose program changes under it, and
    /// may not start it again. False when macOS did not let go of it.
    func holdBack() async -> Bool {
        heldBack = true
        return await !agent.turnOff().isHeld
    }

    /// The app was not replaced after all.
    func holdBackIsOver() async {
        heldBack = false
        await look()
    }

    /// Opens System Settings where the owner turns the service on.
    public func openSystemSettings() async {
        await agent.openSystemSettings()
    }

    private func start() async -> StepOutcome {
        // macOS holds on to the program of the version it was given.
        if await agent.state() == .ofAnotherVersion { _ = await agent.turnOff() }
        var state = await turnOn()
        for seconds in Self.waits where state == .off {
            // A stop may come between two tries, and it counts.
            guard await clock.wait(seconds: seconds), settings.value(of: .serviceRuns) else {
                break
            }
            state = await turnOn()
        }
        isTurnedOff = state == .turnedOffInSettings
        switch state {
        case .on: return .done([:])
        case .turnedOffInSettings: return Self.failed(StepReason.turnedOff)
        case .off, .ofAnotherVersion: return Self.failed(StepReason.macDidNotStart)
        }
    }

    /// Asks macOS, unless the app began to be replaced meanwhile.
    private func turnOn() async -> BackgroundServiceState {
        heldBack ? .off : await agent.turnOn()
    }

    private func stop() async -> StepOutcome {
        let state = await agent.turnOff()
        isTurnedOff = false
        return state.isHeld ? Self.failed(StepReason.macDidNotStop) : .done([:])
    }

    private static func failed(_ reason: String) -> StepOutcome {
        .failed(StepFailure(reason: reason, message: nil, ending: .exited(code: 1)))
    }
}

/// What keeps the service of an installed app from running.
public enum InstalledFault: Sendable, Equatable {
    /// The owner turned it off in System Settings.
    case turnedOff
    /// It doesn't start in this version, and no earlier one is kept.
    case doesNotStart
}

/// What the app says of the service it carries.
public enum InstalledServiceWords {
    /// The owner turned it off.
    public static let turnedOff: AppWords =
        "Lamplighter can't work in the background. It's turned off in System Settings."
    /// The control beside it.
    public static let openSettings: AppWords = "Open System Settings"
    /// This version is broken here, and no earlier one is kept.
    static let doesNotStart: AppWords =
        "This version of Lamplighter doesn't start on your Mac. "
        + "Download Lamplighter again to fix it. Your chats and jobs are safe."
    /// macOS refused every time.
    static let didNotStart: AppWords = "Your Mac didn't start it. Restart your Mac and try again."
    /// macOS did not take it back.
    static let didNotStop: AppWords = "Your Mac didn't stop it. Restart your Mac and try again."
}
