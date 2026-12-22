// Adding an account: whose key it is, the key's way into the Keychain, and
// whether the company takes it. A key the company refuses is taken out of the
// Keychain again, so the page never lists an account that cannot answer.
//
// What is typed is held by the field's own box, and passes through here only
// on its way to the step.

import LinkRecords
import Observation
import Words

/// Where the adding of an account is.
public enum AccountAddStage: Sendable, Equatable {
    /// Nothing was pressed, or the last answer was put away.
    case ready
    /// The key is saved and checked.
    case checking
    /// The company refused the key.
    case rejected
    /// The key could not be saved, with why when the step says.
    case notSaved(StepOutcome)
    /// The key is saved, and the service was not told or did not find it.
    case notTold
    /// The account is there.
    case added
}

/// The presses of the sheet that adds an account, kept while it is open.
@MainActor @Observable public final class AccountAddPresses {
    /// Whose key it is.
    public private(set) var picked: SettingsSecret
    /// Where the adding is.
    public private(set) var stage: AccountAddStage = .ready
    /// The accounts that can be added, in the order they are offered.
    public let choices: [SettingsSecret]
    @ObservationIgnored private let put: SettingsStepPress
    @ObservationIgnored private let remove: SettingsStepPress
    @ObservationIgnored private let tell: TellAfterStep<SecretTookParams, SecretTookReturns>?

    /// The presses of a sheet drawn from a source with this act runner and
    /// this step runner. Nil when there is no account left to add.
    public init?(
        choices: [SettingsSecret], acts: ActRunner?, steps: StepRunner?, source: StepSource
    ) {
        guard let first = choices.first else { return nil }
        self.choices = choices
        picked = first
        put = SettingsStepPress(.secretPut, steps: steps, from: source)
        remove = SettingsStepPress(.secretRemove, steps: steps, from: source)
        tell = acts.map { TellAfterStep(runner: $0, call: Calls.secretTook) }
    }

    /// The owner picked whose key it is.
    public func pick(_ key: SettingsSecret) {
        guard stage != .checking, picked != key else { return }
        picked = key
        stage = .ready
    }

    /// The owner typed in the key's field: what was said of the last key no
    /// longer holds, and a key that starts as one company's do picks it.
    public func typed(startsWith starts: (String) -> Bool) {
        guard stage != .checking else { return }
        stage = .ready
        if let key = SettingsSecret.modelKey(startingAs: starts), choices.contains(key) {
            picked = key
        }
    }

    /// The owner pressed "Connect" with the bytes the field's box gave up.
    /// They are held for the step alone and cleared once it ends.
    public func connect(_ typed: [UInt8]) async {
        let holder = SecretHolder(typed)
        guard stage != .checking else {
            holder.clear()
            return
        }
        stage = .checking
        await put.run([picked.argument], secret: holder)
        guard case .ended(let outcome) = put.stage else {
            // No step runner, as in a picture.
            stage = .ready
            return
        }
        guard case .done = outcome else {
            stage = .notSaved(outcome)
            return
        }
        await tell?.stepEnded(outcome, tell: SecretTookParams(name: picked.rawValue))
        await checked()
    }

    /// The owner pressed the control that tells the service of a key it was
    /// not told of.
    public func tellNow() async {
        stage = .checking
        await tell?.tellNow()
        await checked()
    }

    /// Reads what the service found. A key it could not check, as with no
    /// network, stays: the first chat finds out.
    private func checked() async {
        guard let tell, !tell.notToldYet, tell.act.state == .done,
            let secret = tell.act.result?.secret, secret.set
        else {
            stage = .notTold
            return
        }
        guard secret.works == false else {
            stage = .added
            return
        }
        await remove.run([picked.argument])
        if case .ended(let outcome) = remove.stage {
            await tell.stepEnded(outcome, tell: SecretTookParams(name: picked.rawValue))
        }
        stage = .rejected
    }
}

/// The sheet's words.
public enum AccountAddWords {
    /// The sheet's title.
    public static let title: AppWords = "Add an account"
    /// Closes the sheet with nothing added.
    public static let cancel: AppWords = "Cancel"
    /// The choice of whose key it is, for a reader of the screen.
    public static let whose: AppWords = "Account"
    /// Saves the key and checks it.
    public static let connect: AppWords = "Connect"
    /// While it is saved and checked.
    public static let checking: AppWords = "Checking…"
    /// Under the field.
    public static let kept: AppWords = "Saved in your Mac's Keychain"
    /// Opens the company's page where a key is made.
    public static let getKey: AppWords = "Get an API key"
    /// The browser did not open that page.
    public static let notOpened: AppWords = "Your browser didn't open"
    /// The key was not saved, with no more said.
    public static let notSaved: AppWords = "Couldn't save the key"
    /// The key is saved and the service was not told.
    public static let notTold: AppWords = "The key is saved, but Lamplighter hasn't checked it."
    /// Tells it.
    public static let checkNow: AppWords = "Check it now"

    /// The company refused the key.
    public static func rejected(_ company: AppWords) -> AppWords {
        company + " rejected this key. Make sure you copied all of it."
    }
}
