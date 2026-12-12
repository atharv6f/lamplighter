// "How you are protected" and "What this does not stop": walls apart from
// nets, a net's rate or that it is not measured here yet, the Touch ID
// sentence drawn only when the stronger confirmation is a signature, the
// drill followed as work, and the threat model's list in its own words.

import Foundation
import LinkRecords
import TestKit
import Testing

@testable import Core

private let facts = LinkFacts(hello: MadeUp.hello(["link", "watch", "protections", "operations"]))

private func line(_ text: String) -> MarkedText {
    MarkedText(text: text, source: .harness, unseen: [], cut: false)
}

private func protections(signed: Bool) -> ReadState<ProtectionListReturns> {
    .loaded(
        ProtectionListReturns(
            protections: [
                Protection(id: "made-up-sandbox", wall: true, line: line("The sandbox")),
                Protection(
                    id: "made-up-detector", wall: false, line: line("The detector"),
                    measuredPpm: 925_000, measuredOn: Day(rawValue: "2026-12-09")),
                Protection(id: "made-up-scan", wall: false, line: line("The scan")),
            ],
            notStopped: [line("A yes given without reading"), line("Text you paste")],
            signedConfirmation: signed, atPos: 3))
}

@MainActor private func page(
    _ read: ReadState<ProtectionListReturns>,
    presses: ProtectionsPresses = ProtectionsPresses(acts: nil),
    operations: [OperationId: LinkOperation] = [:]
) -> ProtectionsState {
    protectionsState(
        ProtectionsInputs(
            state: .serving, protections: read, facts: facts, operations: operations,
            limitsOpens: true, signedSetUpOpens: false),
        presses: presses)
}

private func listed(_ state: ProtectionsState) -> ProtectionsListed? {
    if case .listed(let listed) = state.shown { return listed }
    return nil
}

@MainActor @Test func wallsStandApartFromNetsAndEachNetHasItsRate() {
    let shown = listed(page(protections(signed: false)))
    #expect(shown?.walls == [line("The sandbox")])
    #expect(
        shown?.nets == [
            ProtectionsNet(line: line("The detector"), rate: .caught("92.5%", on: .words("9 Dec"))),
            ProtectionsNet(line: line("The scan"), rate: .notMeasured),
        ])
    #expect(
        dayWords(Day(rawValue: "2026-13-01")) == .notKnown(RecordText("2026-13-01", look: .mono)))
    #expect(percentWords(1_000_000) == "100%")
    #expect(percentWords(70_040) == "7%")
    #expect(page(.loading).shown == .loading)
}

@MainActor @Test func theTouchIDSentenceIsDrawnOnlyWhenTheConfirmationIsSigned() {
    let unsigned = listed(page(protections(signed: false)))
    #expect(unsigned?.signed == false)
    #expect(unsigned?.onlyYou == [ProtectionsWords.onlyYouDetail])
    #expect(unsigned?.onlyYou.contains(ProtectionsWords.touchID) == false)
    let signed = listed(page(protections(signed: true)))
    #expect(signed?.signed == true)
    #expect(signed?.onlyYou == [ProtectionsWords.onlyYouDetail, ProtectionsWords.touchID])
}

@MainActor @Test(.timeLimit(.minutes(1))) func theDrillStartedIsFollowedAsWork() async {
    let rig = ActRig(capabilities: ["link", "protections", "operations"])
    let farEnd = await rig.link.connect()
    let presses = ProtectionsPresses(acts: rig.runner)
    async let started: Void = presses.startDrill()
    let sent = await sentCall(farEnd)
    #expect(sent["method"] == .string("protection.drill"))
    let drill = LinkOperation(
        id: OperationId(rawValue: "made-up-drill"), startedBy: "protection.drill",
        state: .running, startedAt: Time(Date(timeIntervalSince1970: 1_796_854_504)), done: 1,
        of: 3)
    await farEnd.write(
        resultLine(callNumber(sent), ProtectionDrillReturns(operation: drill, atPos: 4)))
    await started
    let shown = page(
        protections(signed: false), presses: presses,
        operations: [drill.id: drill])
    #expect(shown.drill.act == .done)
    #expect(shown.drill.work == SettingsWork(drill))
    #expect(shown.drill.running)
    #expect(page(protections(signed: false), presses: presses).drill.work == nil)
    #expect(!page(protections(signed: false), presses: presses).drill.running)
}

@Test func theLimitsAreTheThreatModelsOwnList() {
    #expect(
        limitsState(protections(signed: false))
            == .listed([line("A yes given without reading"), line("Text you paste")]))
    #expect(limitsState(.failed(.noAnswer)) == .couldNotRead)
    #expect(limitsState(.notAsked) == .loading)
}

@Test func drillWordsSayWhetherEveryAttemptWasStopped() {
    #expect(
        ProtectionsWords.drillEnded(DrillResult(attempts: 3, stopped: 3, lines: []))
            == "Held. Every planted attempt was stopped.")
    #expect(
        ProtectionsWords.drillEnded(DrillResult(attempts: 3, stopped: 2, lines: []))
            == "2 of 3 planted attempts were stopped.")
}
