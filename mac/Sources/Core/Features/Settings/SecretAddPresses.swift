// What the owner presses on the page that adds a secret: the choice of
// secret, "Save to the Keychain", the control that tells the service when it
// could not be told at once, and "Look again". The value goes from the
// field's box into the step's holder at the press, and from there only to
// the command's standard input. Opened from the first run's "Add a key", a
// good save hands the owner back to the set-up.

import LinkRecords
import Observation

/// The page's presses, kept while the page is open.
@MainActor @Observable public final class SecretAddPresses {
    /// The secret the value is for.
    public var picked: SettingsSecret
    /// The step that puts the value in the Keychain.
    public let put: SettingsStepPress
    /// Telling the service, by name, once the secret is in the Keychain.
    public let tell: TellAfterStep<SecretTookParams, SecretTookReturns>?
    /// The act that starts the scan of saved data.
    public let scan: ActControl<SecretScanParams, SecretScanReturns>?
    /// What a save that put the value in the Keychain does next.
    @ObservationIgnored private let whenSaved: @MainActor () -> Void

    /// The presses of a page drawn from a source with this act runner and
    /// this step runner, opened on a secret. `whenSaved` runs once a save
    /// put the value in the Keychain, whether or not the service was told.
    public init(
        acts: ActRunner?, steps: StepRunner?, source: StepSource, picked: SettingsSecret,
        whenSaved: @escaping @MainActor () -> Void = {}
    ) {
        self.picked = picked
        self.whenSaved = whenSaved
        put = SettingsStepPress(.secretPut, steps: steps, from: source)
        tell = acts.map { TellAfterStep(runner: $0, call: Calls.secretTook) }
        scan = acts?.control(for: Calls.secretScan)
    }

    /// The owner pressed "Save to the Keychain" with the bytes the field's
    /// box gave up. They are held for the step alone and cleared once it
    /// ends, whether it ran or not. Then the service is told, by name.
    public func save(_ typed: [UInt8]) async {
        let holder = SecretHolder(typed)
        let secret = picked
        await put.run([secret.argument], secret: holder)
        guard case .ended(let outcome) = put.stage else { return }
        await tell?.stepEnded(outcome, tell: SecretTookParams(name: secret.rawValue))
        if case .done = outcome {
            whenSaved()
        }
    }

    /// The owner pressed the control that tells the service.
    public func tellNow() async {
        await tell?.tellNow()
    }

    /// The owner pressed "Look again".
    public func startScan() async {
        await scan?.press(SecretScanParams())
    }
}

/// Whether the page that adds a secret was opened from the first run's
/// "Add a key": the page before it on the trail is the first run.
public func secretAddOpenedFromFirstRun(_ trail: [Route]) -> Bool {
    trail.dropLast().last == .setUp(.firstRun)
}
