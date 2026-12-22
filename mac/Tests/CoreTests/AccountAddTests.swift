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
        presses = try #require(
            AccountAddPresses(
                choices: SettingsSecret.modelKeys, acts: acts.runner, steps: steps.runner,
                source: .main))
    }

    /// Connects while the service answers each time it is told, with what
    /// its check found.
    func connect(found: [Secret]) async {
        let farEnd = await acts.link.connect()
        async let connected: Void = presses.connect(typed)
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
    rig.presses.pick(.openai)
    await rig.connect(found: [Secret(name: "openai", set: true, works: true)])
    #expect(rig.presses.stage == .added)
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

@MainActor @Test func aKeysStartPicksItsCompanyAmongThoseThatCanBeAdded() throws {
    func picked(_ key: String, among choices: [SettingsSecret]) throws -> SettingsSecret {
        let presses = try #require(
            AccountAddPresses(choices: choices, acts: nil, steps: nil, source: .main))
        presses.typed(startsWith: key.hasPrefix)
        return presses.picked
    }
    let all = SettingsSecret.modelKeys
    #expect(try picked("sk-ant-made-up", among: all.reversed()) == .anthropic)
    #expect(try picked("sk-or-made-up", among: all) == .openrouter)
    #expect(try picked("sk-made-up", among: all) == .openai)
    #expect(try picked("made-up", among: all) == .anthropic)
    // One that is there already is not picked, whatever the key starts as.
    #expect(try picked("sk-ant-made-up", among: [.openai, .openrouter]) == .openai)
}

@MainActor @Test func withEveryAccountAddedThereIsNoSheet() {
    #expect(AccountAddPresses(choices: [], acts: nil, steps: nil, source: .main) == nil)
}

@MainActor @Test func pickingAnotherCompanyPutsTheLastAnswerAway() async throws {
    let rig = try AddRig(output(#"{"ok": false, "reason": "made_up"}"#))
    await rig.presses.connect(typed)
    #expect(rig.presses.stage != .ready)
    rig.presses.pick(.anthropic)
    #expect(rig.presses.stage != .ready)
    rig.presses.pick(.openrouter)
    #expect(rig.presses.stage == .ready)
    #expect(rig.presses.picked == .openrouter)
}
