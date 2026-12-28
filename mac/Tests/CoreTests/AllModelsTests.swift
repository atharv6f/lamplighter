// The page of all models: whose each is, how much it reads and what it costs.

import LinkRecords
import Testing
import Words

@testable import Core

private let key = ModelsMadeUp.provider(
    "anthropic",
    [
        ProviderModel(
            name: "new", label: "Made-Up New", window: 1_000_000, inputPrice: 4_000_000,
            cachedPrice: 200_000, outputPrice: 20_000_000),
        ProviderModel(name: "unpriced", label: "Made-Up Unpriced", window: 200_000),
        ProviderModel(
            name: "gift", label: "Made-Up Gift", window: 128_000, inputPrice: 0, cachedPrice: 0,
            outputPrice: 0),
    ])

private func rows(
    _ providers: [ModelProvider] = [key], apps: [AppOnThisMac] = [], models: [Model] = [],
    typed: String = ""
) -> [AllModelsRow] {
    allModels(
        ModelsMadeUp.sources(ModelsMadeUp.models(models), providers: providers, apps: apps),
        typed: typed)
}

private func called(_ rows: [AllModelsRow]) -> [String] { rows.map { characters($0.name) } }

@Test func eachModelSaysItsWindowAndWhatItsCompanyAsks() {
    let all = rows()
    #expect(called(all) == ["Made-Up New", "Made-Up Unpriced", "Made-Up Gift"])
    #expect(all.map(\.window) == ["1M", "200K", "128K"])
    #expect(all[0].cost == .prices(input: "$4.00", cached: "$0.20", output: "$20.00"))
    #expect(all[1].cost == .words("Not listed"))
    #expect(all[2].cost == .words("Free"))
    // Nothing to tell apart, so nothing is said of whose they are.
    #expect(all.allSatisfy { $0.place == nil })
}

@Test func aModelOfThePlanHasNoPriceOfItsOwn() {
    #expect(rows([ModelsMadeUp.plan()]).map(\.cost) == [.words("In your plan")])
}

@Test func twoOfOneNameSayWhoseTheyAre() {
    let same = ModelsMadeUp.provider(
        "openai", [ProviderModel(name: "p", label: "Made-Up Plan 1", window: 200_000)])
    #expect(
        rows([same, ModelsMadeUp.plan()]).map(\.place)
            == [.words("OpenAI"), .words(ModelPickWords.plan)])
}

@Test func theModelsOnThisMacComeLastAndAreFree() {
    let ollama = AppOnThisMac(
        app: .ollama, state: .ready,
        models: [
            AppModel(name: "a", label: "Made-Up Here", window: 262_144, canDelete: false),
            AppModel(name: "b", label: "Made-Up Unsaid", canDelete: false),
            AppModel(name: "c", label: "Made-Up Unfit", unfit: .noTools, canDelete: false),
        ])
    let named = Model(
        name: "local", label: "Made-Up Local 9B", onThisMac: true, priced: false,
        window: 131_072, thinking: [])
    let all = rows(apps: [ollama], models: [named]).dropFirst(3)
    #expect(called(Array(all)) == ["Made-Up Here", "Made-Up Unsaid", "Made-Up Local 9B"])
    #expect(all.map(\.window) == ["256K", nil, "128K"])
    #expect(all.allSatisfy { $0.cost == .words("Free") && $0.place == .words("On this Mac") })
}

@Test func whatIsTypedLooksThroughNamesAndCompanies() {
    let models = [ModelsMadeUp.local]
    #expect(called(rows(models: models, typed: "gift")) == ["Made-Up Gift"])
    #expect(called(rows(models: models, typed: " ANTHROPIC new ")) == ["Made-Up New"])
    #expect(called(rows(models: models, typed: "this mac")) == ["Made-Up Local 9B"])
    #expect(rows(models: models, typed: "nothing like it").isEmpty)
}
