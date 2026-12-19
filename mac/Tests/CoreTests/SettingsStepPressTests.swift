// A settings control that runs a Mac step: a step behind a card runs only
// from the card's second press, a step that runs long ends with its last
// result line, and a secret is cleared whether the step ran or not.

import Foundation
import LinkRecords
import Ports
import TestKit
import Testing

@testable import Core

@MainActor @Test func aStepBehindACardRunsOnlyFromTheCardsSecondPress() async {
    for step in [Step.serviceUpdate, .serviceUninstall] {
        let rig = SettingsStepRig(output(#"{"ok": true}"#))
        let press = SettingsStepPress(step, steps: rig.runner, from: .main)
        await press.confirm()
        #expect(press.stage == .atRest, "\(step)")
        #expect(await rig.argumentLists.isEmpty, "\(step)")
        press.ask()
        #expect(press.stage == .asking)
        press.cancel()
        await press.confirm()
        #expect(await rig.argumentLists.isEmpty, "\(step)")
        press.ask()
        await press.confirm()
        #expect(press.stage == .ended(.done([:])), "\(step)")
        #expect(await rig.argumentLists.count == 1, "\(step)")
    }
}

@MainActor @Test func anUpdateEndsWithItsLastResultLine() async {
    let rig = SettingsStepRig(
        output(
            #"{"pulled": 3}"# + "\n" + #"not one object"# + "\n"
                + #"{"ok": false, "reason": "made_up_reason", "message": "made-up words"}"#))
    let press = SettingsStepPress(.serviceUpdate, steps: rig.runner, from: .main)
    press.ask()
    await press.confirm()
    #expect(
        press.stage
            == .ended(
                .failed(
                    StepFailure(
                        reason: "made_up_reason", message: "made-up words",
                        ending: .exited(code: 0)))))
    #expect(await rig.argumentLists == [["service", "update", "--json"]])
}

@MainActor @Test func anUpdateWithNoResultLineIsABadOutput() async {
    let rig = SettingsStepRig(output(#"{"pulled": 3}"#))
    let press = SettingsStepPress(.serviceUpdate, steps: rig.runner, from: .main)
    press.ask()
    await press.confirm()
    #expect(
        press.stage
            == .ended(
                .failed(
                    StepFailure(
                        reason: StepReason.badOutput, message: nil, ending: .exited(code: 0)))))
}

@MainActor @Test func aStepFromASourceThatMayNotRunItRunsNothing() async {
    let rig = SettingsStepRig(output(#"{"ok": true}"#))
    let press = SettingsStepPress(.serviceUninstall, steps: rig.runner, from: .trial)
    press.ask()
    await press.confirm()
    #expect(press.stage == .ended(.notRun(.notFromThisSource)))
    #expect(await rig.argumentLists.isEmpty)
}

@MainActor @Test func aSecretIsClearedWhenNothingCanRun() async {
    let secret = SecretHolder(Array("made-up-secret".utf8))
    let press = SettingsStepPress(.secretPut, steps: nil, from: .main)
    await press.run([.name("anthropic", from: ["anthropic"])], secret: secret)
    #expect(secret.isEmpty)
    #expect(press.stage == .atRest)
}
