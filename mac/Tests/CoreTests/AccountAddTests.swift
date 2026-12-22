// Adding an account: the key goes to the step's standard input and nowhere
// else, what the service found decides the ending, and a key the company
// refuses does not stay in the Keychain.

import LinkRecords
import TestKit
import Testing

@testable import Core

private let typed = Array("sk-made-up".utf8)

@MainActor private final class AddRig {
    let acts = ActRig(capabilities: ["link", "secrets"])
    let steps: SettingsStepRig
    let presses: AccountAddPresses

    init(_ program: ScriptedProgram = output(#"{"ok": true}"#)) throws {
        steps = SettingsStepRig(program)
        presses = AccountAddPresses(
            choices: SettingsSecret.modelKeys, acts: acts.runner, steps: steps.runner,
            source: .main)
    }

    /// Connects while the service answers each time it is told, with what
    /// its check found.
    func connect(found: [Secret], key: [UInt8] = typed) async {
        let farEnd = await acts.link.connect()
        async let connected: Void = presses.connect(key)
        for secret in found {
            let line = await sentCall(farEnd)
            #expect(line["method"] == .string("secret.took"))
            #expect(line["params"]?["name"] == .string(secret.name))
            await farEnd.write(
                resultLine(callNumber(line), SecretTookReturns(secret: secret, atPos: 5)))
        }
        await connected
    }
}

extension Json {
    fileprivate subscript(name: String) -> Json? {
        if case .object(let fields) = self { fields[name] } else { nil }
    }
}

@MainActor @Test(.timeLimit(.minutes(1))) func aKeyThatWorksAddsItsAccount() async throws {
    let rig = try AddRig()
    rig.presses.pick(.company(.openai))
    await rig.connect(found: [Secret(name: "openai", set: true, works: true)])
    #expect(rig.presses.stage == .added)
    #expect(rig.presses.name == "openai")
    #expect(await rig.steps.argumentLists == [["secrets", "put", "openai"]])
    #expect(await rig.steps.inputs == [typed])
}

@MainActor @Test(.timeLimit(.minutes(1))) func aKeyThatCouldNotBeCheckedStays() async throws {
    let rig = try AddRig()
    await rig.connect(found: [Secret(name: "anthropic", set: true, works: nil)])
    #expect(rig.presses.stage == .added)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aKeyTheServiceDidNotFindIsNotAnAccountYet()
    async throws
{
    let rig = try AddRig()
    await rig.connect(found: [Secret(name: "anthropic", set: false)])
    #expect(rig.presses.stage == .notTold)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aRefusedKeyIsTakenOutOfTheKeychainAgain()
    async throws
{
    let rig = try AddRig()
    await rig.connect(found: [
        Secret(name: "anthropic", set: true, works: false), Secret(name: "anthropic", set: false),
    ])
    #expect(rig.presses.stage == .rejected)
    #expect(
        await rig.steps.argumentLists == [
            ["secrets", "put", "anthropic"], ["secrets", "remove", "anthropic"],
        ])
    // Typing the next key puts the refusal away.
    rig.presses.typed(startsWith: { _ in false })
    #expect(rig.presses.stage == .ready)
}

@MainActor @Test func aKeyThatCouldNotBeSavedSaysWhy() async throws {
    let rig = try AddRig(output(#"{"ok": false, "reason": "made_up", "message": "No room"}"#))
    await rig.presses.connect(typed)
    guard case .notSaved(.failed(let failure)) = rig.presses.stage else {
        Issue.record("ended \(rig.presses.stage)")
        return
    }
    #expect(failure.message == "No room")
}

@MainActor @Test(.timeLimit(.minutes(1))) func aServiceThatWasNotToldCanBeToldLater() async throws {
    let rig = try AddRig()
    rig.acts.sendSwitch.mayBeSent = false
    await rig.presses.connect(typed)
    #expect(rig.presses.stage == .notTold)
    rig.acts.sendSwitch.mayBeSent = true
    let farEnd = await rig.acts.link.connect()
    async let told: Void = rig.presses.tellNow()
    let line = await sentCall(farEnd)
    await farEnd.write(
        resultLine(
            callNumber(line),
            SecretTookReturns(
                secret: Secret(name: "anthropic", set: true, works: true), atPos: 5)))
    await told
    #expect(rig.presses.stage == .added)
}

@MainActor @Test func aKeysStartPicksItsCompanyAmongThoseThatCanBeAdded() {
    func picked(_ key: String, among choices: [SettingsSecret]) -> AccountChoice? {
        let presses = AccountAddPresses(choices: choices, acts: nil, steps: nil, source: .main)
        presses.typed(startsWith: key.hasPrefix)
        return presses.picked
    }
    let all = SettingsSecret.modelKeys
    #expect(picked("sk-ant-made-up", among: all.reversed()) == .company(.anthropic))
    #expect(picked("sk-or-made-up", among: all) == .company(.openrouter))
    #expect(picked("sk-made-up", among: all) == .company(.openai))
    #expect(picked("made-up", among: all) == .company(.anthropic))
    #expect(picked("AIza-made-up", among: all) == .company(.google))
    // One that is there already is not picked, whatever the key starts as.
    #expect(picked("sk-ant-made-up", among: [.openai, .openrouter]) == .company(.openai))
}

@MainActor @Test func withEveryCompanyAddedOnlyTheSearchIsLeft() async {
    let presses = AccountAddPresses(choices: [], acts: nil, steps: nil, source: .main)
    #expect(presses.picked == nil)
    await presses.connect(typed)
    #expect(presses.stage == .ready)
    presses.pick(.address)
    presses.change()
    #expect(presses.picked == nil)
}

private let provider = OtherProvider(
    name: "made_up_models", label: "Made-Up Models", address: "https://api.made-up.example/v1",
    page: "https://made-up.example/docs")

@MainActor @Test(.timeLimit(.minutes(1))) func anotherProvidersKeyIsSavedUnderItsName() async throws
{
    let rig = try AddRig()
    rig.presses.search = "made"
    rig.presses.pick(.provider(provider))
    // Its name is in the search no more, and the key's field is there.
    #expect(rig.presses.search.isEmpty)
    // Many providers' keys start as OpenAI's do, and this one is picked.
    rig.presses.typed(startsWith: "sk-made-up".hasPrefix)
    #expect(rig.presses.picked == .provider(provider))
    await rig.connect(found: [Secret(name: "made_up_models", set: true, works: nil)])
    #expect(rig.presses.stage == .added)
    #expect(rig.presses.name == "made_up_models")
    #expect(await rig.steps.argumentLists == [["secrets", "put", "made_up_models"]])
}

private let savedAt = output(#"{"ok": true, "name": "models__example"}"#)

@MainActor @Test(.timeLimit(.minutes(1))) func anAddressIsSavedUnderTheNameTheCommandMade()
    async throws
{
    let rig = try AddRig(savedAt)
    rig.presses.pick(.address)
    rig.presses.address = " https://models.example/v1 "
    await rig.connect(found: [Secret(name: "models__example", set: true, works: true)])
    #expect(rig.presses.stage == .added)
    #expect(rig.presses.name == "models__example")
    #expect(
        await rig.steps.argumentLists == [["secrets", "put-at", "https://models.example/v1"]])
    #expect(await rig.steps.inputs == [typed])
}

@MainActor @Test(.timeLimit(.minutes(1))) func anAddressWithNoModelsIsTakenOutAgain() async throws {
    let rig = try AddRig(savedAt)
    rig.presses.pick(.address)
    rig.presses.address = "https://models.example/v1"
    await rig.connect(found: [
        Secret(name: "models__example", set: true, works: nil),
        Secret(name: "models__example", set: false),
    ])
    #expect(rig.presses.stage == .noModels)
    #expect(await rig.steps.argumentLists.last == ["secrets", "remove", "models__example"])
}

@MainActor @Test(.timeLimit(.minutes(1))) func anAddressThatNeedsAKeySaysSoWhenNoneWasTyped()
    async throws
{
    let rig = try AddRig(savedAt)
    rig.presses.pick(.address)
    rig.presses.address = "https://models.example/v1"
    await rig.connect(
        found: [
            Secret(name: "models__example", set: true, works: false),
            Secret(name: "models__example", set: false),
        ], key: [])
    #expect(rig.presses.stage == .keyNeeded)
}

@MainActor @Test func whatCannotBeAnAddressIsNotRun() async throws {
    let rig = try AddRig(savedAt)
    rig.presses.pick(.address)
    rig.presses.address = "not an address"
    await rig.presses.connect(typed)
    #expect(rig.presses.stage == .notAnAddress)
    #expect(await rig.steps.argumentLists.isEmpty)
}

@MainActor @Test func aCommandThatNamesNoAccountSavedNothingTheAppCanShow() async throws {
    let rig = try AddRig()
    rig.presses.pick(.address)
    rig.presses.address = "https://models.example/v1"
    await rig.presses.connect(typed)
    #expect(rig.presses.stage == .notSaved(.done([:])))
}

@MainActor @Test func changeGoesBackToTheCompanies() {
    let presses = AccountAddPresses(
        choices: [.openai, .google], acts: nil, steps: nil, source: .main)
    presses.pick(.provider(provider))
    presses.change()
    #expect(presses.picked == .company(.openai))
}

@MainActor @Test func changePutsTheLastAnswerAway() async throws {
    let rig = try AddRig(output(#"{"ok": false, "reason": "made_up"}"#))
    rig.presses.pick(.provider(provider))
    await rig.presses.connect(typed)
    #expect(rig.presses.stage != .ready)
    rig.presses.change()
    #expect(rig.presses.stage == .ready)
}

@Test func aProviderIsFoundByItsNameOrItsHost() {
    func other(_ label: String, _ address: String) -> OtherProvider {
        OtherProvider(name: label, label: label, address: address, page: "")
    }
    let all = [
        other("Big Mist", "https://mist.example/v1"),
        other("Mistral", "https://api.one.example/openai/v1"),
        other("Third", "https://third.example/v1"),
    ]
    func found(_ typed: String) -> [String] { providersFound(typed, in: all).map(\.label) }
    // Names that start with what is typed come first.
    #expect(found("mist") == ["Mistral", "Big Mist"])
    #expect(found(" Mist ") == ["Mistral", "Big Mist"])
    #expect(found("THIRD.example") == ["Third"])
    #expect(found("mist big") == ["Big Mist"])
    #expect(found("mist third").isEmpty)
    #expect(found("  ").isEmpty)
    // What comes after the host is no name of the provider.
    #expect(found("openai").isEmpty)
    let many = (1...9).map { other("Many \($0)", "https://many.example") }
    #expect(providersFound("many", in: many).count == 6)
    #expect(all[1].host == RecordText("api.one.example", look: .host))
}

@Test func theWordsNameTheCompanyOnlyWhenTheAppKnowsIt() {
    #expect(AccountAddWords.field(.company(.google)) == "Google API key")
    #expect(AccountAddWords.field(.provider(provider)) == "API key")
    #expect(AccountAddWords.field(.address) == "API key (optional)")
    #expect(
        AccountAddWords.rejected(.company(.google))
            == "Google rejected this key. Make sure you copied all of it.")
    #expect(
        AccountAddWords.rejected(.address)
            == "This key was rejected. Make sure you copied all of it.")
}

@MainActor @Test func pickingAnotherCompanyPutsTheLastAnswerAway() async throws {
    let rig = try AddRig(output(#"{"ok": false, "reason": "made_up"}"#))
    await rig.presses.connect(typed)
    #expect(rig.presses.stage != .ready)
    rig.presses.pick(.company(.anthropic))
    #expect(rig.presses.stage != .ready)
    rig.presses.pick(.company(.openrouter))
    #expect(rig.presses.stage == .ready)
    #expect(rig.presses.picked == .company(.openrouter))
}
