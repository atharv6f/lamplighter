// The secrets page: what each row offers by whether its secret is set and
// which source drew the page, a name this app does not know offering
// nothing, a removal only from its card's second press and then told to the
// service by name, and the scan followed from the store.

import Foundation
import LinkRecords
import TestKit
import Testing

@testable import Core

private let facts = LinkFacts(hello: MadeUp.hello(["link", "watch", "secrets"]))
private let zone = DrawingZone(ownerZone: "Europe/Lisbon", orThisMacs: "UTC")

private func listed(_ secrets: [Secret]) -> ReadState<SecretListReturns> {
    .loaded(SecretListReturns(secrets: secrets, rev: Rev(rawValue: "made-up-rev"), atPos: 2))
}

@MainActor private func page(
    _ read: ReadState<SecretListReturns>, presses: SetSecretsPresses,
    operations: [OperationId: LinkOperation] = [:]
) -> SetSecretsState {
    setSecretsState(
        SetSecretsInputs(
            state: .serving, secrets: read, facts: facts, operations: operations, zone: zone,
            connectionsOpen: true),
        presses: presses)
}

private func rows(_ state: SetSecretsState) -> [SetSecretsRow] {
    if case .listed(let rows) = state.rows { return rows }
    return []
}

@MainActor @Test func aSetSecretOffersCheckReplaceAndRemoveAndAMissingOneOnlyAdd() {
    let presses = SetSecretsPresses(acts: nil, steps: nil, source: .main)
    let shown = rows(
        page(
            listed([
                Secret(name: "anthropic", set: true),
                Secret(name: "heartbeat", set: false),
            ]), presses: presses))
    #expect(shown.map(\.secret) == [.known(.anthropic), .known(.heartbeat)])
    #expect(shown[0].check == .yes)
    #expect(shown[0].put)
    #expect(shown[0].remove == .drawn(.atRest))
    #expect(shown[1].check == .leftOut)
    #expect(shown[1].put)
    #expect(shown[1].remove == .leftOut)
}

@MainActor @Test func thePhonesTokenIsListedOnlyWhileOneIsSaved() {
    let presses = SetSecretsPresses(acts: nil, steps: nil, source: .main)
    func named(set: Bool) -> [SetSecretsName] {
        rows(page(listed([Secret(name: "telegram", set: set)]), presses: presses)).map(\.secret)
    }
    #expect(named(set: false).isEmpty)
    #expect(named(set: true) == [.known(.telegram)])
}

@MainActor @Test func aNameThisAppDoesNotKnowIsShownAndOffersNothing() {
    let presses = SetSecretsPresses(acts: nil, steps: nil, source: .main)
    let shown = rows(page(listed([Secret(name: "made_up_secret", set: true)]), presses: presses))
    #expect(shown.map(\.secret) == [.notKnown(RecordText("made_up_secret", look: .mono))])
    #expect(shown[0].check == .leftOut)
    #expect(!shown[0].put)
    #expect(shown[0].remove == .leftOut)
}

@MainActor @Test func theSignInToAChatGptPlanIsNoRowHere() {
    let presses = SetSecretsPresses(acts: nil, steps: nil, source: .main)
    let secrets = [Secret(name: "chatgpt", set: true), Secret(name: "openai", set: true)]
    #expect(rows(page(listed(secrets), presses: presses)).map(\.secret) == [.known(.openai)])
}

@MainActor @Test func theTrialCopysPageRunsNoStep() {
    let presses = SetSecretsPresses(acts: nil, steps: nil, source: .trial)
    let state = page(listed([Secret(name: "anthropic", set: true)]), presses: presses)
    #expect(!state.add)
    #expect(!rows(state)[0].put)
    #expect(rows(state)[0].remove == .leftOut)
}

@MainActor @Test func aCheckSaysWhetherItWorkedAndWhen() {
    let presses = SetSecretsPresses(acts: nil, steps: nil, source: .main)
    let checkedAt = Time(Date(timeIntervalSince1970: 1_796_854_504))
    let shown = rows(
        page(
            listed([
                Secret(name: "anthropic", set: true, works: false, checkedAt: checkedAt)
            ]), presses: presses))
    #expect(
        shown[0].checked
            == SettingsSecretCheck(
                found: .doesNotWork, when: dayAndTime(checkedAt.date, in: zone)))
}

@MainActor @Test func aSecretWithNoFormToCheckSaysItWasFoundAndWhen() {
    let presses = SetSecretsPresses(acts: nil, steps: nil, source: .main)
    let checkedAt = Time(Date(timeIntervalSince1970: 1_796_854_504))
    let shown = rows(
        page(
            listed([
                Secret(name: "heartbeat", set: true, works: nil, checkedAt: checkedAt),
                Secret(name: "telegram", set: true, works: nil, checkedAt: nil),
            ]), presses: presses))
    #expect(
        shown[0].checked
            == SettingsSecretCheck(
                found: .inKeychain, when: dayAndTime(checkedAt.date, in: zone)))
    // Never checked: nothing is said about it yet.
    #expect(shown[1].checked == nil)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aRemovalRunsOnlyFromItsCardAndIsToldByName()
    async
{
    let steps = SettingsStepRig(output(#"{"ok": true}"#))
    let acts = ActRig(capabilities: ["link", "secrets"])
    let farEnd = await acts.link.connect()
    let presses = SetSecretsPresses(acts: acts.runner, steps: steps.runner, source: .main)
    await presses.remove(.telegram)
    #expect(await steps.argumentLists.isEmpty)
    presses.askRemove(.telegram)
    async let removed: Void = presses.remove(.telegram)
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("secret.took"))
    guard case .object(let params) = line["params"] else {
        Issue.record("no params")
        return
    }
    #expect(params["name"] == .string("telegram"))
    await farEnd.write(
        resultLine(
            callNumber(line),
            SecretTookReturns(secret: Secret(name: "telegram", set: false), atPos: 5)))
    await removed
    #expect(await steps.argumentLists == [["secrets", "remove", "telegram"]])
}

@MainActor @Test func aRemovalTheServiceCouldNotBeToldOfSaysSo() async {
    let steps = SettingsStepRig(output(#"{"ok": true}"#))
    let acts = ActRig(capabilities: ["link", "secrets"])
    acts.sendSwitch.mayBeSent = false
    let presses = SetSecretsPresses(acts: acts.runner, steps: steps.runner, source: .main)
    presses.askRemove(.heartbeat)
    await presses.remove(.heartbeat)
    let shown = rows(page(listed([Secret(name: "heartbeat", set: false)]), presses: presses))
    #expect(shown[0].notTold == .yes)
    // The row still draws the removal's ending, though the secret is gone.
    #expect(shown[0].remove == .drawn(.ended(.done([:]))))
}

@MainActor @Test(.timeLimit(.minutes(1))) func theScanIsFollowedFromTheStore() async {
    let acts = ActRig(capabilities: ["link", "secrets"])
    let farEnd = await acts.link.connect()
    let presses = SetSecretsPresses(acts: acts.runner, steps: nil, source: .main)
    async let started: Void = presses.startScan()
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("secret.scan"))
    let id = OperationId(rawValue: "made-up-op")
    let running = LinkOperation(
        id: id, startedBy: "secret.scan", state: .running,
        startedAt: Time(Date(timeIntervalSince1970: 1_796_854_504)), done: 2, of: 8)
    await farEnd.write(
        resultLine(callNumber(line), SecretScanReturns(operation: running, atPos: 5)))
    await started
    let shown = page(listed([]), presses: presses, operations: [id: running])
    #expect(shown.scan.progress == .running(part: 0.25, line: nil))
    #expect(shown.scan.running)
    let done = LinkOperation(
        id: id, startedBy: "secret.scan", state: .done,
        startedAt: Time(Date(timeIntervalSince1970: 1_796_854_504)),
        result: .object([
            "looked_in": .array([.string("log")]), "hits": .int(0), "lines": .array([]),
        ]))
    #expect(
        page(listed([]), presses: presses, operations: [id: done]).scan.progress
            == .done(ScanResult(lookedIn: ["log"], hits: 0, lines: [])))
    #expect(!page(listed([]), presses: presses, operations: [id: done]).scan.running)
}
