// The secrets page as one value: one row for each secret the service
// lists, with "Check", "Replace" and "Remove" while it is in the Keychain
// and "Add" while it is not, the scan of saved data, and the row that points
// to the sign-ins in Connections. A secret's value never reaches this page.

import LinkRecords
import Words

/// The secrets page.
public struct SetSecretsState: Sendable, Equatable {
    /// The secrets' rows.
    public let rows: SetSecretsRows
    /// Whether "Add a secret" is drawn: the source may put one.
    public let add: Bool
    /// "Look for a secret in saved data", and what the last look found.
    public let scan: SetSecretsScan
    /// Whether the row that points to Connections is drawn.
    public let signIns: Bool
}

/// The secrets' rows, as the read has them.
public enum SetSecretsRows: Sendable, Equatable {
    /// The list is on its way.
    case loading
    /// The list could not be read.
    case couldNotRead
    /// One row for each secret listed.
    case listed([SetSecretsRow])
}

/// One secret's row.
public struct SetSecretsRow: Sendable, Equatable {
    /// Which secret: one of the four this app knows, or a name it does not,
    /// shown as given and never passed to a command.
    public let secret: SetSecretsName
    /// Whether the Keychain has it.
    public let isSet: Bool
    /// What the last check found, with when: nil when never checked.
    public let checked: SettingsSecretCheck?
    /// "Check": tells the service to read it again and check it.
    public let check: MaySend
    /// Where the last check's act is.
    public let checkAct: ActState
    /// "Replace" while it is set, or "Add" while it is not: both open the
    /// page that adds a secret.
    public let put: Bool
    /// "Remove", after its card.
    public let remove: SettingsStepControl
    /// After a removal, whether the service has not been told yet, and
    /// whether the control that tells it may be pressed.
    public let notTold: MaySend?
}

/// A secret's name on its row.
public enum SetSecretsName: Sendable, Equatable {
    /// One of the secrets this app knows.
    case known(SettingsSecret)
    /// A name this app does not know.
    case notKnown(RecordText)
}

/// What the last check of a secret found.
public struct SettingsSecretCheck: Sendable, Equatable {
    /// What it found.
    public let found: SettingsSecretFound
    /// When it was checked, in the owner's zone.
    public let when: AppWords?
}

/// The scan of saved data: whether it may be started, and how the last
/// one this page started stands.
public struct SetSecretsScan: Sendable, Equatable {
    /// Whether "Look for a secret in saved data" may be pressed now.
    public let may: MaySend
    /// Where the act that starts it is.
    public let act: ActState
    /// The scan the act started, while it runs and once it ended.
    public let progress: SettingsWork<ScanResult>?

    /// Whether the scan this page started still runs: a second waits until
    /// it ends.
    public var running: Bool {
        if case .running = progress { true } else { false }
    }
}

/// What the secrets page is built from beyond its presses.
public struct SetSecretsInputs: Sendable {
    /// The main source's state.
    public let state: WatcherState
    /// The secrets, as the page's read holds them.
    public let secrets: ReadState<SecretListReturns>
    /// What the last hello of the source said it offers.
    public let facts: LinkFacts?
    /// The long work the store holds.
    public let operations: [OperationId: LinkOperation]
    /// The zone times are drawn in.
    public let zone: DrawingZone
    /// Whether the gate opens Connections.
    public let connectionsOpen: Bool

    /// Gathers the inputs.
    public init(
        state: WatcherState, secrets: ReadState<SecretListReturns>, facts: LinkFacts?,
        operations: [OperationId: LinkOperation], zone: DrawingZone, connectionsOpen: Bool
    ) {
        self.state = state
        self.secrets = secrets
        self.facts = facts
        self.operations = operations
        self.zone = zone
        self.connectionsOpen = connectionsOpen
    }
}

/// The secrets page from its inputs and its presses.
@MainActor public func setSecretsState(_ inputs: SetSecretsInputs, presses: SetSecretsPresses)
    -> SetSecretsState
{
    let rows: SetSecretsRows
    switch inputs.secrets {
    case .notAsked, .loading: rows = .loading
    case .failed: rows = .couldNotRead
    case .loaded(let answer):
        // The sign-in to a ChatGPT plan is an account on the models page, and
        // nothing the owner could type here. A bot's token is one the app no
        // longer asks for.
        rows = .listed(
            answer.secrets.filter {
                $0.name != ChatGptPlan.name
                    && ($0.set || $0.name != SettingsSecret.telegram.rawValue)
            }
            .map { secretRow($0, inputs, presses) })
    }
    let started = presses.scan?.result?.operation.id
    return SetSecretsState(
        rows: rows,
        add: Step.secretPut.mayRun(from: presses.source, notSetUp: inputs.state.isNotSetUp),
        scan: SetSecretsScan(
            may: inputs.state.maySend(Calls.secretScan.row, offered: inputs.facts),
            act: presses.scan?.state ?? .ready,
            progress: started.flatMap { inputs.operations[$0] }.map(SettingsWork.init)),
        signIns: inputs.connectionsOpen)
}

@MainActor private func secretRow(
    _ secret: Secret, _ inputs: SetSecretsInputs, _ presses: SetSecretsPresses
) -> SetSecretsRow {
    guard let known = SettingsSecret(rawValue: secret.name) else {
        // A name this app does not know is shown, and nothing is offered on
        // it: a step takes a name only from the app's own list.
        return SetSecretsRow(
            secret: .notKnown(RecordText(secret.name, look: .mono)), isSet: secret.set,
            checked: check(secret, inputs.zone), check: .leftOut, checkAct: .ready, put: false,
            remove: .leftOut, notTold: nil)
    }
    let source = presses.source
    let presses = presses.of(known)
    let mayTell = inputs.state.maySend(Calls.secretTook.row, offered: inputs.facts)
    return SetSecretsRow(
        secret: .known(known), isSet: secret.set, checked: check(secret, inputs.zone),
        check: secret.set ? mayTell : .leftOut, checkAct: presses.check?.state ?? .ready,
        put: Step.secretPut.mayRun(from: source, notSetUp: inputs.state.isNotSetUp),
        remove: secret.set || presses.remove.stage != .atRest
            ? presses.remove.control(inputs.state) : .leftOut,
        notTold: presses.tell?.notToldYet == true ? mayTell : nil)
}

/// What the last check found. A secret the service has no form for is
/// checked only by reading it, so a read with no verdict still says it was
/// found, rather than nothing.
private func check(_ secret: Secret, _ zone: DrawingZone) -> SettingsSecretCheck? {
    let found: SettingsSecretFound
    switch secret.works {
    case true?: found = .works
    case false?: found = .doesNotWork
    case nil:
        guard secret.set, secret.checkedAt != nil else { return nil }
        found = .inKeychain
    }
    return SettingsSecretCheck(
        found: found, when: secret.checkedAt.map { dayAndTime($0.date, in: zone) })
}

/// What a check of a secret found.
public enum SettingsSecretFound: Sendable, Equatable {
    /// It is in the Keychain and its form is right.
    case works
    /// It is in the Keychain and its form is wrong.
    case doesNotWork
    /// It is in the Keychain, and the service has no form to check it by.
    case inKeychain
}
