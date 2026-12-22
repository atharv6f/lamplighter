// The page that adds a secret, as one value: which secret, whether "Save to
// the Keychain" is drawn, how the last save went and what the service found
// when it read the secret again, and the scan of saved data. What the owner
// types is held only by the field's own box and the step's holder, so this
// value has nowhere to keep it.

import LinkRecords
import Words

/// The page that adds a secret.
public struct SecretAddState: Sendable, Equatable {
    /// The secret the value is for.
    public let picked: SettingsSecret
    /// "Save to the Keychain": left out where the source may not put a
    /// secret, and otherwise drawn at its stage.
    public let save: SettingsStepControl
    /// After a save, what the service found when it read the secret again.
    public let found: SecretAddFound?
    /// After a save, whether the service has not been told yet, and whether
    /// the control that tells it may be pressed.
    public let notTold: MaySend?
    /// The scan of saved data.
    public let scan: SetSecretsScan
}

extension SecretAddState {
    /// The scan's control: "Look" until this page has looked, and "Look
    /// again" after.
    public var scanControl: AppWords {
        scan.progress == nil ? SecretAddWords.look : SecretAddWords.lookAgain
    }

    /// What the scan does, under its row until this page has looked: the
    /// row alone, "Saved data", said nothing of what a look is for.
    public var scanDetail: AppWords? {
        scan.progress == nil ? SecretAddWords.savedDataDetail : nil
    }
}

/// What the service found when it read a secret again after a save.
public enum SecretAddFound: Sendable, Equatable {
    /// It is not in the Keychain.
    case missing
    /// It is there and works.
    case works
    /// It is there and did not work.
    case doesNotWork
    /// It is there and was not checked.
    case notChecked
}

/// What the page is built from beyond its presses.
public struct SecretAddInputs: Sendable {
    /// The main source's state.
    public let state: WatcherState
    /// What the last hello of the source said it offers.
    public let facts: LinkFacts?
    /// The long work the store holds.
    public let operations: [OperationId: LinkOperation]

    /// Gathers the inputs.
    public init(
        state: WatcherState, facts: LinkFacts?, operations: [OperationId: LinkOperation]
    ) {
        self.state = state
        self.facts = facts
        self.operations = operations
    }
}

/// The page from its inputs and its presses.
@MainActor public func secretAddState(_ inputs: SecretAddInputs, presses: SecretAddPresses)
    -> SecretAddState
{
    let told = presses.tell?.act.result?.secret
    let started = presses.scan?.result?.operation.id
    return SecretAddState(
        picked: presses.picked,
        save: presses.put.control(inputs.state),
        found: told.map(found),
        notTold: presses.tell?.notToldYet == true
            ? inputs.state.maySend(Calls.secretTook.row, offered: inputs.facts) : nil,
        scan: SetSecretsScan(
            may: inputs.state.maySend(Calls.secretScan.row, offered: inputs.facts),
            act: presses.scan?.state ?? .ready,
            progress: started.flatMap { inputs.operations[$0] }.map(SettingsWork.init)))
}

private func found(_ secret: Secret) -> SecretAddFound {
    guard secret.set else { return .missing }
    switch secret.works {
    case true?: return .works
    case false?: return .doesNotWork
    case nil: return .notChecked
    }
}
