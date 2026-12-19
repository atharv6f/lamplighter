// The page that adds a secret: the value goes to the step's standard input
// and nowhere else, the page's state never holds it, the service is told by
// name once it is in the Keychain, and what the service found is shown.

import Foundation
import LinkRecords
import TestKit
import Testing

@testable import Core

private let facts = LinkFacts(hello: MadeUp.hello(["link", "watch", "secrets"]))
private let madeUpSecret = "sk-made-up-0000"

@MainActor private func page(_ presses: SecretAddPresses, state: WatcherState = .serving)
    -> SecretAddState
{
    secretAddState(
        SecretAddInputs(state: state, facts: facts, operations: [:]), presses: presses)
}

@MainActor @Test(.timeLimit(.minutes(1))) func theValueGoesOnlyToTheStepAndTheServiceIsTold()
    async
{
    let steps = SettingsStepRig(output(#"{"ok": true}"#))
    let acts = ActRig(capabilities: ["link", "secrets"])
    let farEnd = await acts.link.connect()
    let presses = SecretAddPresses(
        acts: acts.runner, steps: steps.runner, source: .main, picked: .anthropic)
    async let saved: Void = presses.save(Array(madeUpSecret.utf8))
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("secret.took"))
    #expect(!String(describing: line).contains(madeUpSecret))
    await farEnd.write(
        resultLine(
            callNumber(line),
            SecretTookReturns(secret: Secret(name: "anthropic", set: true, works: true), atPos: 5)))
    await saved
    #expect(await steps.argumentLists == [["secrets", "put", "anthropic"]])
    #expect(await steps.inputs == [Array(madeUpSecret.utf8)])
    let shown = page(presses)
    #expect(shown.found == .works)
    #expect(shown.notTold == nil)
}

@MainActor @Test func thePagesStateNeverHoldsWhatWasTyped() async {
    let steps = SettingsStepRig(output(#"{"ok": true}"#))
    let presses = SecretAddPresses(
        acts: nil, steps: steps.runner, source: .main, picked: .telegram)
    await presses.save(Array(madeUpSecret.utf8))
    #expect(!String(describing: page(presses)).contains(madeUpSecret))
    #expect(!String(describing: presses.put.stage).contains(madeUpSecret))
}

@MainActor @Test func aSaveTheServiceCouldNotBeToldOfSaysSo() async {
    let steps = SettingsStepRig(output(#"{"ok": true}"#))
    let acts = ActRig(capabilities: ["link", "secrets"])
    acts.sendSwitch.mayBeSent = false
    let presses = SecretAddPresses(
        acts: acts.runner, steps: steps.runner, source: .main, picked: .heartbeat)
    await presses.save(Array(madeUpSecret.utf8))
    #expect(page(presses).notTold == .yes)
    #expect(page(presses).found == nil)
}

@MainActor @Test func aFailedSaveTellsNothing() async {
    let steps = SettingsStepRig(
        output(#"{"ok": false, "reason": "made_up_reason", "message": "made-up words"}"#))
    let acts = ActRig(capabilities: ["link", "secrets"])
    acts.sendSwitch.mayBeSent = false
    let presses = SecretAddPresses(
        acts: acts.runner, steps: steps.runner, source: .main, picked: .heartbeat)
    await presses.save(Array(madeUpSecret.utf8))
    #expect(page(presses).notTold == nil)
}

@MainActor @Test func theTrialCopysPageCannotSave() {
    let presses = SecretAddPresses(acts: nil, steps: nil, source: .trial, picked: .anthropic)
    #expect(page(presses).save == .leftOut)
    let fromMain = SecretAddPresses(acts: nil, steps: nil, source: .main, picked: .anthropic)
    #expect(page(fromMain).save == .drawn(.atRest))
}

@MainActor @Test func onlyASaveThatPutTheValueInTheKeychainGoesOn() async {
    var goneOn = 0
    let saved = SecretAddPresses(
        acts: nil, steps: SettingsStepRig(output(#"{"ok": true}"#)).runner, source: .main,
        picked: .anthropic, whenSaved: { goneOn += 1 })
    await saved.save(Array(madeUpSecret.utf8))
    #expect(goneOn == 1)
    let failed = SecretAddPresses(
        acts: nil,
        steps: SettingsStepRig(output(#"{"ok": false, "reason": "made_up_reason"}"#)).runner,
        source: .main, picked: .anthropic, whenSaved: { goneOn += 1 })
    await failed.save(Array(madeUpSecret.utf8))
    #expect(goneOn == 1)
}

@Test func theFormGoesBackIntoTheSetUpOnlyFromTheFirstRun() {
    let form = Route.settings(.secretAdd(name: "anthropic"))
    #expect(secretAddOpenedFromFirstRun([.setUp(.firstRun), form]))
    #expect(!secretAddOpenedFromFirstRun([.settings(.secrets), form]))
    #expect(!secretAddOpenedFromFirstRun([.setUp(.models), form]))
    #expect(!secretAddOpenedFromFirstRun([form]))
}

@Test func theScanSaysWhatItLooksForUntilThePageHasLooked() {
    func shown(_ progress: SettingsWork<ScanResult>?) -> SecretAddState {
        SecretAddState(
            picked: .anthropic, save: .leftOut, found: nil, notTold: nil,
            scan: SetSecretsScan(may: .yes, act: .ready, progress: progress))
    }
    let before = shown(nil)
    #expect(before.scanControl == "Look")
    #expect(before.scanDetail == SecretAddWords.savedDataDetail)
    let after = shown(.done(ScanResult(lookedIn: ["log"], hits: 0, lines: [])))
    #expect(after.scanControl == "Look again")
    #expect(after.scanDetail == nil)
    #expect(shown(.running(part: nil, line: nil)).scanDetail == nil)
}
