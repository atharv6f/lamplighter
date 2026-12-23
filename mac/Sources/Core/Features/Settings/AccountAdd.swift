// Adding an account: whose key it is, the key's way into the Keychain, and
// whether the provider takes it. A key the provider refuses is taken out of
// the Keychain again, so the page never lists an account that cannot answer.
// An address that gives no list of models is taken out again too: it is
// mistyped, or away, and nothing at it could be picked.
//
// What is typed is held by the field's own box, and passes through here only
// on its way to the step.

import Foundation
import LinkRecords
import Observation
import Words

/// Where the adding of an account is.
public enum AccountAddStage: Sendable, Equatable {
    /// Nothing was pressed, or the last answer was put away.
    case ready
    /// The key is saved and checked.
    case checking
    /// The provider refused the key.
    case rejected
    /// The address takes no question without a key, and none was typed.
    case keyNeeded
    /// What is typed as an address cannot be one.
    case notAnAddress
    /// The address the owner typed gave no list of models.
    case noModels
    /// The key could not be saved, with why when the step says.
    case notSaved(StepOutcome)
    /// The key is saved, and the service was not told or did not find it.
    case notTold
    /// The account is there.
    case added
}

/// The presses of the sheet that adds an account, kept while it is open.
@MainActor @Observable public final class AccountAddPresses {
    /// Whose key it is. Nil until the owner looks for a provider, when every
    /// company's account is there.
    public private(set) var picked: AccountChoice?
    /// What is typed in the search for another provider.
    public var search = ""
    /// What is typed as the address of an account.
    public var address = ""
    /// Where the adding is.
    public private(set) var stage: AccountAddStage = .ready
    /// The companies whose account can be added, in the order they are offered.
    public let choices: [SettingsSecret]
    /// The account that was added, by its name in the Keychain.
    public private(set) var name = ""
    @ObservationIgnored private let put: SettingsStepPress
    @ObservationIgnored private let putAt: SettingsStepPress
    @ObservationIgnored private let remove: SettingsStepPress
    @ObservationIgnored private let tell: TellAfterStep<SecretTookParams, SecretTookReturns>?

    /// The presses of a sheet drawn from a source with this act runner and
    /// this step runner.
    public init(
        choices: [SettingsSecret], acts: ActRunner?, steps: StepRunner?, source: StepSource
    ) {
        self.choices = choices
        picked = choices.first.map(AccountChoice.company)
        put = SettingsStepPress(.secretPut, steps: steps, from: source)
        putAt = SettingsStepPress(.secretPutAt, steps: steps, from: source)
        remove = SettingsStepPress(.secretRemove, steps: steps, from: source)
        tell = acts.map { TellAfterStep(runner: $0, call: Calls.secretTook) }
    }

    /// The owner picked whose key it is.
    public func pick(_ choice: AccountChoice) {
        guard stage != .checking, picked != choice else { return }
        picked = choice
        search = ""
        stage = .ready
    }

    /// The owner goes back from a provider they found to the companies and
    /// the search.
    public func change() {
        guard stage != .checking else { return }
        picked = choices.first.map(AccountChoice.company)
        stage = .ready
    }

    /// The owner typed in the key's field: what was said of the last key no
    /// longer holds, and a key that starts as one company's do picks it.
    public func typed(startsWith starts: (String) -> Bool) {
        guard stage != .checking else { return }
        stage = .ready
        // Other providers' keys start as one of these too.
        guard case .company? = picked,
            let key = SettingsSecret.modelKey(startingAs: starts), choices.contains(key)
        else { return }
        picked = .company(key)
    }

    /// The owner pressed "Connect" with the bytes the field's box gave up.
    /// They are held for the step alone and cleared once it ends.
    public func connect(_ typed: [UInt8]) async {
        let holder = SecretHolder(typed)
        let hasKey = !typed.isEmpty
        guard stage != .checking, let picked else {
            holder.clear()
            return
        }
        stage = .checking
        let step = picked == .address ? putAt : put
        await step.run([argument(picked)], secret: holder)
        guard case .ended(let outcome) = step.stage else {
            // No step runner, as in a picture.
            stage = .ready
            return
        }
        if picked == .address, outcome == .notRun(.argumentDoesNotFit) {
            stage = .notAnAddress
            return
        }
        guard case .done(let fields) = outcome, let saved = savedAs(picked, fields) else {
            stage = .notSaved(outcome)
            return
        }
        name = saved
        await tell?.stepEnded(outcome, tell: SecretTookParams(name: saved))
        await checked()
        if stage == .rejected, !hasKey { stage = .keyNeeded }
    }

    /// The account's name. The command makes the one of an address, and says
    /// it.
    private func savedAs(_ picked: AccountChoice, _ fields: [String: Json]) -> String? {
        switch picked {
        case .company(let key): return key.rawValue
        case .provider(let provider): return provider.name
        case .address:
            guard case .string(let name)? = fields["name"] else { return nil }
            return name
        }
    }

    private func argument(_ picked: AccountChoice) -> StepArgument {
        switch picked {
        case .company(let key): key.argument
        // The service's own list named it.
        case .provider(let provider): .name(provider.name, from: [provider.name])
        case .address: .address(address.trimmingCharacters(in: .whitespaces))
        }
    }

    /// The owner pressed the control that tells the service of a key it was
    /// not told of.
    public func tellNow() async {
        stage = .checking
        await tell?.tellNow()
        await checked()
    }

    /// Reads what the service found. A provider's key it could not check, as
    /// with no network, stays: the first chat finds out.
    private func checked() async {
        guard let tell, !tell.notToldYet, tell.act.state == .done,
            let secret = tell.act.result?.secret, secret.set
        else {
            stage = .notTold
            return
        }
        if secret.works == false {
            await takeOut(tell)
            stage = .rejected
        } else if secret.works == nil, picked == .address {
            await takeOut(tell)
            stage = .noModels
        } else {
            stage = .added
        }
    }

    private func takeOut(_ tell: TellAfterStep<SecretTookParams, SecretTookReturns>) async {
        await remove.run([.name(name, from: [name])])
        if case .ended(let outcome) = remove.stage {
            await tell.stepEnded(outcome, tell: SecretTookParams(name: name))
        }
    }
}

/// The sheet's words.
public enum AccountAddWords {
    /// The sheet's title.
    public static let title: AppWords = "Add an account"
    /// Opens the key's form.
    public static let enterKey: AppWords = "Enter an API key"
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
    /// Opens another provider's own page about its models.
    public static let documentation: AppWords = "Documentation"
    /// The browser did not open that page.
    public static let notOpened: AppWords = "Your browser didn't open"
    /// The key was not saved, with no more said.
    public static let notSaved: AppWords = "Couldn't save the key"
    /// The key is saved and the service was not told.
    public static let notTold: AppWords = "The key is saved, but Lamplighter hasn't checked it."
    /// Tells it.
    public static let checkNow: AppWords = "Check it now"

    /// In the search box while it is empty.
    public static let search: AppWords = "Search other providers"
    /// The last of what the search found: a provider that is not on the list.
    public static let custom: AppWords = "Custom provider"
    /// Goes back from a provider that was picked.
    public static let change: AppWords = "Change"
    /// The field for a custom provider's address.
    public static let address: AppWords = "URL"
    /// In that field while it is empty.
    public static let addressExample: AppWords = "https://example.com/v1"
    /// The key's field, for a provider the app has no name of its own for.
    public static let key: AppWords = "API key"
    /// The key's field for a custom provider, which may take none.
    public static let keyOptional: AppWords = "API key (optional)"
    /// The address gave no list of models.
    public static let noModels: AppWords = "Couldn't find any models at this URL."

    /// The address needs a key, and none was typed.
    public static let keyNeeded: AppWords = "This URL needs an API key."
    /// What is typed cannot be an address.
    public static let notAnAddress: AppWords = "This isn't a valid URL."

    /// The provider refused the key.
    public static func rejected(_ choice: AccountChoice?) -> AppWords {
        guard case .company(let key)? = choice, let company = key.company else {
            return "This key was rejected. Make sure you copied all of it."
        }
        return company + " rejected this key. Make sure you copied all of it."
    }

    /// What the key's field is called.
    public static func field(_ choice: AccountChoice?) -> AppWords {
        switch choice {
        case .company(let secret)?: secret.words
        case .address?: keyOptional
        case .provider?, nil: key
        }
    }
}
