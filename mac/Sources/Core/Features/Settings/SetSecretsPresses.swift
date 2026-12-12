// What the owner presses on the secrets page: "Check" and "Remove" on each
// secret's row, the control that tells the service after a removal it was
// not told of, and the scan of saved data. Each secret has its own controls,
// so a press on one row never stands for another.

import LinkRecords
import Observation

/// The secrets page's presses, kept while the page is open.
@MainActor @Observable public final class SetSecretsPresses {
    /// The source that drew the page, for its steps.
    public let source: StepSource
    /// The act that starts the scan. None on a source that takes no act.
    public let scan: ActControl<SecretScanParams, SecretScanReturns>?
    @ObservationIgnored private let rows: [SettingsSecret: SetSecretsRowPresses]

    /// The presses of a page drawn from a source with this act runner and
    /// this step runner.
    public init(acts: ActRunner?, steps: StepRunner?, source: StepSource) {
        self.source = source
        scan = acts?.control(for: Calls.secretScan)
        rows = Dictionary(
            uniqueKeysWithValues: SettingsSecret.allCases.map {
                ($0, SetSecretsRowPresses(acts: acts, steps: steps, source: source))
            })
    }

    /// The controls of one secret's row.
    func of(_ secret: SettingsSecret) -> SetSecretsRowPresses {
        // Every secret this app knows has its row's controls.
        rows[secret]!
    }

    /// The owner pressed "Check" on a row: the service reads the secret
    /// again and checks it. The value is not in the call.
    public func check(_ secret: SettingsSecret) async {
        await of(secret).check?.press(SecretTookParams(name: secret.rawValue))
    }

    /// The owner pressed "Remove" on a row: its card asks for the second
    /// press.
    public func askRemove(_ secret: SettingsSecret) {
        of(secret).remove.ask()
    }

    /// The owner pressed "Cancel" on a row's card.
    public func cancelRemove(_ secret: SettingsSecret) {
        of(secret).remove.cancel()
    }

    /// The card's second press: the secret is taken out of the Keychain,
    /// then the service is told, by name.
    public func remove(_ secret: SettingsSecret) async {
        let row = of(secret)
        await row.remove.confirm([secret.argument])
        guard case .ended(let outcome) = row.remove.stage else { return }
        await row.tell?.stepEnded(outcome, tell: SecretTookParams(name: secret.rawValue))
    }

    /// The owner pressed the control that tells the service of a removal
    /// it was not told of.
    public func tellNow(_ secret: SettingsSecret) async {
        await of(secret).tell?.tellNow()
    }

    /// The owner pressed "Look for a secret in saved data".
    public func startScan() async {
        await scan?.press(SecretScanParams())
    }
}

/// The controls of one secret's row.
@MainActor final class SetSecretsRowPresses {
    /// "Check".
    let check: ActControl<SecretTookParams, SecretTookReturns>?
    /// "Remove", after its card.
    let remove: SettingsStepPress
    /// Telling the service after the removal.
    let tell: TellAfterStep<SecretTookParams, SecretTookReturns>?

    init(acts: ActRunner?, steps: StepRunner?, source: StepSource) {
        check = acts?.control(for: Calls.secretTook)
        remove = SettingsStepPress(.secretRemove, steps: steps, from: source)
        tell = acts.map { TellAfterStep(runner: $0, call: Calls.secretTook) }
    }
}
