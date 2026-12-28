// Every model that can be picked, with how much it reads at once and what the
// company asks for it: the models of each account, then those on this Mac.

import LinkRecords
import Words

/// The page of all models.
public enum AllModelsState: Sendable, Equatable {
    /// The models are on their way.
    case loading
    /// The models could not be read.
    case couldNotRead
    /// The models that hold what the owner typed, or all of them.
    case listed([AllModelsRow])
}

/// One model on the page.
public struct AllModelsRow: Sendable, Hashable {
    /// Its name.
    public let name: RecordText
    /// Where it is: on this Mac, or the account, for a name that two have.
    public let place: AccountTitle?
    /// How much it reads at once. Nil when its app does not say.
    public let window: AppWords?
    /// What it costs.
    public let cost: ModelCost
}

/// What a model costs.
public enum ModelCost: Sendable, Hashable {
    /// The company's prices of a million tokens: read, read again from its
    /// cache, and written.
    case prices(input: AppWords, cached: AppWords, output: AppWords)
    /// One thing to say in place of the prices.
    case words(AppWords)
}

/// The page, looked through with what the owner typed.
@MainActor public func allModelsState(loader: ReadLoader, typed: String) -> AllModelsState {
    let models = loader.state(Calls.modelList, ModelListParams())
    let providers = loader.state(Calls.modelProviders, ModelProvidersParams())
    if models.hasFailed || providers.hasFailed { return .couldNotRead }
    guard let sources = loader.modelSources else { return .loading }
    return .listed(allModels(sources, typed: typed))
}

/// The rows: each account's models as the service gives them, the newest
/// first, then the models on this Mac.
func allModels(_ sources: ModelSources, typed: String) -> [AllModelsRow] {
    let words = typed.lowercased().split(separator: " ")
    let ofAccounts = sources.providers.flatMap { provider in
        provider.models.map { (provider: provider, model: $0) }
    }
    let times = Dictionary(grouping: ofAccounts) { $0.model.label }.mapValues(\.count)
    let hosted = ofAccounts.filter { provider, model in
        holds(words, "\(model.label) \(provider.label)")
    }.map { provider, model in
        AllModelsRow(
            name: RecordText(model.label),
            place: times[model.label, default: 0] > 1 ? provider.titleInList : nil,
            window: tokensWords(model.window), cost: cost(of: model, in: provider))
    }
    let here = onThisMac(sources).filter { name, _ in
        holds(words, "\(name) \(ModelPickWords.onThisMac.text)")
    }.map { name, window in
        AllModelsRow(
            name: RecordText(name), place: .words(ModelPickWords.onThisMac),
            window: window.map(tokensWords), cost: .words(AllModelsWords.free))
    }
    return hosted + here
}

private func holds(_ words: [Substring], _ text: String) -> Bool {
    let text = text.lowercased()
    return words.allSatisfy(text.contains)
}

/// The models that are here and can be used, with how much each reads at once.
private func onThisMac(_ sources: ModelSources) -> [(name: String, window: Int?)] {
    let names = NamesOnThisMac(sources)
    let found = sources.offered.filter { $0.model.unfit == nil }.map { app, model in
        (name: names.of(model, in: app), window: model.window)
    }
    return found + namedOnly(sources).map { (name: names.ofSettings($0), window: $0.window) }
}

private func cost(of model: ProviderModel, in provider: ModelProvider) -> ModelCost {
    if provider.isPlan { return .words(AllModelsWords.inPlan) }
    guard let input = model.inputPrice, let cached = model.cachedPrice,
        let output = model.outputPrice
    else { return .words(AllModelsWords.notListed) }
    if input == 0, output == 0 { return .words(AllModelsWords.free) }
    return .prices(
        input: priceWords(input), cached: priceWords(cached), output: priceWords(output))
}

/// The words of the page.
public enum AllModelsWords {
    /// Its title.
    public static let title: AppWords = "All models"
    /// In the search box while it is empty.
    public static let search: AppWords = "Search"
    /// Over the names.
    public static let model: AppWords = "Model"
    /// Over how much each reads at once.
    public static let window: AppWords = "Context window"
    /// Over the price of what a model reads.
    public static let input: AppWords = "Input"
    /// Over the price of what it reads again.
    public static let cached: AppWords = "Cached input"
    /// Over the price of what it writes.
    public static let output: AppWords = "Output"
    /// In place of the prices, for a model of the owner's ChatGPT plan.
    public static let inPlan: AppWords = "In your plan"
    /// In place of the prices, for a model that costs nothing.
    public static let free: AppWords = "Free"
    /// In place of the prices, when the service has none.
    public static let notListed: AppWords = "Not listed"
    /// Under the table.
    public static let note: AppWords = """
        Prices are per million tokens. A token is about four letters. These are the \
        companies' own prices, and they can change.
        """
}
