// The one list of models: which of an account's models show before the owner
// types, what typing looks through, the backup's "None", and what picking
// each model names.

import LinkRecords
import Testing

@testable import Core

@Test func anAccountShowsItsNewestFewAndTheOneInUse() {
    var offered = ModelsMadeUp.priced(8)
    offered[7] = ProviderModel(name: "made-up-8", label: "Made-Up 8", model: "paid")
    let sources = ModelsMadeUp.sources(
        ModelsMadeUp.models([ModelsMadeUp.paid], main: "paid"),
        providers: [ModelsMadeUp.provider("anthropic", offered)])
    let list = modelPickList(for: .main, from: sources, typed: "")
    #expect(list.groups.map(\.title) == [.words("Anthropic")])
    #expect(
        names(list) == [
            ["Made-Up 1", "Made-Up 2", "Made-Up 3", "Made-Up 4", "Made-Up 5", "Made-Up 8"]
        ])
    #expect(list.groups[0].rows.map(\.isChosen) == [false, false, false, false, false, true])
    #expect(list.isLong)
    #expect(list.hasPrices)
    #expect(list.groups[0].rows[0].input == "$4")
    #expect(list.groups[0].rows[0].output == "$20")
}

@Test func whatIsTypedLooksThroughEveryModelAndTheCompanysName() {
    let sources = ModelsMadeUp.sources(
        ModelsMadeUp.models([ModelsMadeUp.local], main: "local", backup: nil),
        providers: [
            ModelsMadeUp.provider("anthropic", ModelsMadeUp.priced(8)),
            ModelsMadeUp.provider("openai", ModelsMadeUp.priced(8)),
        ])
    #expect(
        names(modelPickList(for: .main, from: sources, typed: "UP 7")) == [
            ["Made-Up 7"], ["Made-Up 7"],
        ])
    // The words may be in the model's name or its company's, in any order.
    let one = modelPickList(for: .main, from: sources, typed: "7 openai")
    #expect(one.groups.map(\.title) == [.words("OpenAI")])
    #expect(names(one) == [["Made-Up 7"]])
    #expect(modelPickList(for: .main, from: sources, typed: "nothing like it").groups.isEmpty)
    // The backup's "None" is no model, so it is not among what was looked for.
    #expect(modelPickList(for: .backup, from: sources, typed: "7 openai").groups.count == 1)
}

@Test func theBackupMayBeNoneAndIsNeverTheMainModel() {
    let sources = ModelsMadeUp.sources(
        ModelsMadeUp.models([ModelsMadeUp.local, ModelsMadeUp.paid], main: "local"),
        providers: [
            ModelsMadeUp.provider(
                "anthropic", [ProviderModel(name: "made-up", label: "Made-Up Paid 2")])
        ])
    let list = modelPickList(for: .backup, from: sources, typed: "")
    #expect(names(list) == [["None"], ["Made-Up Paid 2"]])
    #expect(list.groups[0].title == nil)
    #expect(list.groups[0].rows[0].isChosen)
    #expect(list.groups[0].rows[0].pick == .none)
    #expect(!list.isLong)
    #expect(!list.hasPrices)
    #expect(
        names(modelPickList(for: .main, from: sources, typed: "")) == [
            ["Made-Up Paid 2"], ["Made-Up Local 9B"],
        ])
}

@Test func thisMacListsWhatItsAppsOfferAndWhatIsComingButNothingThatCannotBeUsed() {
    let sources = ModelsMadeUp.sources(
        ModelsMadeUp.models([ModelsMadeUp.local], main: "local"),
        apps: [
            AppOnThisMac(
                app: .ollama, state: .ready,
                models: [
                    AppModel(name: "fits", label: "Fits 7B", canDelete: false),
                    AppModel(
                        name: "blind", label: "No Tools 2B", unfit: .noTools, canDelete: false),
                    AppModel(
                        name: "known", label: "Known 9B", model: "local", canDelete: false),
                ])
        ], downloads: [ModelsMadeUp.download(.downloading)])
    let list = modelPickList(for: .main, from: sources, typed: "")
    #expect(list.groups.map(\.title) == [.words("On this Mac")])
    #expect(names(list) == [["Fits 7B", "Known 9B", "Made-Up Coming 35B"]])
    #expect(
        list.groups[0].rows.map(\.pick) == [
            .onThisMac(.ollama, "fits"), .named("local"),
            .onThisMac(.lamplighter, "made-up/coming.gguf"),
        ])
    #expect(list.groups[0].rows[1].isChosen)
    let failed = ModelsMadeUp.sources(
        sources.models, downloads: [ModelsMadeUp.download(.failed)])
    #expect(names(modelPickList(for: .main, from: failed, typed: "")) == [["Made-Up Local 9B"]])
}

@Test func aModelWhoseAppIsClosedSaysSoInTheList() {
    let kept = Model(name: "kept", onThisMac: true, priced: false, app: .ollama)
    let sources = ModelsMadeUp.sources(
        ModelsMadeUp.models([kept, ModelsMadeUp.local], main: "local"),
        apps: [AppOnThisMac(app: .ollama, state: .closed, models: [])])
    let rows = modelPickList(for: .main, from: sources, typed: "").groups[0].rows
    #expect(rows.map(\.pick) == [.named("kept"), .named("local")])
    #expect(rows.map(\.away) == ["Not running", nil])
}

@Test func twoModelsOfOneNameSayWhereEachIsFrom() throws {
    let twin = "Made-Up Local 9B"
    let sources = ModelsMadeUp.sources(
        ModelsMadeUp.models([ModelsMadeUp.local, ModelsMadeUp.other], main: "other"),
        apps: [
            AppOnThisMac(
                app: .lamplighter, state: .ready,
                models: [AppModel(name: "/made/up/9b.gguf", label: twin, canDelete: true)])
        ])
    #expect(
        names(modelPickList(for: .main, from: sources, typed: "")) == [
            [twin + " (Downloaded)", twin + " (local)", "Made-Up Other 4B"]
        ])
}

@Test func aRenamedModelIsListedByItsNewNameAndIsNoTwinOfAnother() {
    let twin = "Made-Up Local 9B"
    let renamed = Model(
        name: "other", label: twin, shownAs: "Work", onThisMac: true, priced: false, up: true)
    let file = AppModel(name: "9b", label: twin, shownAs: "Home", canDelete: false)
    let sources = ModelsMadeUp.sources(
        ModelsMadeUp.models([ModelsMadeUp.local, renamed], main: "local"),
        apps: [AppOnThisMac(app: .ollama, state: .ready, models: [file])])
    #expect(names(modelPickList(for: .main, from: sources, typed: "")) == [["Home", twin, "Work"]])
    #expect(names(modelPickList(for: .main, from: sources, typed: "wor")) == [["Work"]])
}

@Test func aNewAccountsNewestModelIsOfferedUnlessItIsTheMainOneAlready() {
    let offered = [
        ProviderModel(name: "made-up-new", label: "Made-Up New", model: "paid"),
        ProviderModel(name: "made-up-old", label: "Made-Up Old"),
    ]
    func newest(main: String?) -> ModelPickRow? {
        newestModel(
            of: "openai",
            ModelsMadeUp.sources(
                ModelsMadeUp.models([ModelsMadeUp.paid], main: main),
                providers: [
                    ModelsMadeUp.provider("anthropic", ModelsMadeUp.priced(1)),
                    ModelsMadeUp.provider("openai", offered),
                ]))
    }
    #expect(newest(main: nil)?.name == RecordText("Made-Up New"))
    #expect(newest(main: nil)?.pick == .named("paid"))
    #expect(newest(main: "paid") == nil)
}

@Test func anAccountTheAppHasNoNameForIsAGroupUnderTheServicesName() {
    let sources = ModelsMadeUp.sources(
        ModelsMadeUp.models([]),
        providers: [ModelsMadeUp.provider("made-up-company", ModelsMadeUp.priced(2))])
    let groups = modelPickList(for: .main, from: sources, typed: "").groups
    #expect(groups.map(\.title) == [.record(RecordText("made-up-company"))])
    #expect(groups.first?.rows.first?.pick == .ofAccount("made-up-company", "made-up-1"))
}
