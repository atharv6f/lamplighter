// The set-up's pages about models as values, made from the models page's own
// state, so a model reads the same in both places.

import LinkRecords
import Words

/// The page that asks for a first model, or for one more account.
public struct SetUpModelState: Sendable, Equatable {
    /// The page's title.
    public let title: AppWords
    /// The companies whose key is not there yet. Empty until the service runs.
    public let companies: [SettingsSecret]
    /// Whether "Continue with ChatGPT" is drawn: not once the plan is there.
    public let offersPlan: Bool
    /// Whether "Enter an API key" is drawn: not where no key can be saved.
    public let offersKey: Bool
    /// Whether "Use a model on this Mac" is drawn: not when one more account
    /// is all that was asked for.
    public let offersThisMac: Bool
    /// Whether the rows can be pressed.
    public let isReady: Bool
    /// Why they cannot, when they cannot.
    public let waiting: AppWords?
    /// Whether to say that the models could not be read. Not while the
    /// service is on its way: nothing can be read yet, and they are read once
    /// it is there.
    public let isNotRead: Bool
    /// Whether a model can answer already, as when one runs on this Mac.
    public let hasMain: Bool
    /// The way out.
    public let wayOut: SetUpWayOut
}

/// The way out of the page that asks for a model.
public enum SetUpWayOut: Sendable, Equatable {
    /// Back to the page it was opened from.
    case back(SetUpPage)
    /// On to the home page, with no model that can answer.
    case notNow

    /// What it says.
    public var words: AppWords {
        switch self {
        case .back: SetUpWords.back
        case .notNow: SetUpWords.notNow
        }
    }
}

/// The page from the models, once they are read, and the service's state.
public func setUpModelState(_ models: SetModelsState, state: WatcherState) -> SetUpModelState {
    var listed: SetModelsListed?
    if case .listed(let read) = models { listed = read }
    let hasMain = listed?.main.name != nil
    let isReady = listed?.choose.sends == true
    // Once linked, what is missing is only the first answer.
    let waiting = isReady || state == .serving ? nil : state.controlsOffWords
    return SetUpModelState(
        title: hasMain ? AccountAddWords.title : SetUpWords.model,
        companies: listed?.canAdd ?? [],
        offersPlan: !isReady || listed?.offersPlan == true,
        offersKey: !isReady || listed?.addAccount == true,
        offersThisMac: !hasMain, isReady: isReady,
        waiting: waiting, isNotRead: models == .couldNotRead && waiting == nil,
        hasMain: hasMain,
        wayOut: hasMain ? .back(.ready) : state.isNotSetUp ? .back(.welcome) : .notNow)
}

/// The page of the models on this Mac.
public enum SetUpThisMacState: Sendable, Equatable {
    /// They are looked for.
    case looking
    /// They could not be read.
    case couldNotRead
    /// None is here, so the page searches for one to download.
    case noneFound
    /// The models, and the one that is picked. None is picked when none can
    /// be used.
    case found([SetModelsLocal], picked: ModelPick?)
}

/// The page from the models, the reads that look on this Mac, and what the
/// owner picked.
public func setUpThisMacState(
    _ models: SetModelsState, apps: ReadState<ModelOnAppsReturns>,
    downloads: ReadState<ModelDownloadsReturns>, picked: ModelPick?
) -> SetUpThisMacState {
    if apps.hasFailed || downloads.hasFailed { return .couldNotRead }
    switch models {
    case .couldNotRead: return .couldNotRead
    case .loading: return .looking
    case .listed(let listed):
        guard apps.answer != nil, downloads.answer != nil else { return .looking }
        guard !listed.onThisMac.isEmpty else { return .noneFound }
        let picks = listed.onThisMac.compactMap(\.pick)
        // A model that went away since is no longer picked.
        let still = picked.flatMap { picks.contains($0) ? $0 : nil }
        return .found(listed.onThisMac, picked: still ?? picks.first)
    }
}
