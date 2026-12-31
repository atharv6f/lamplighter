// "Try another model": a comparison read measure by measure, and the
// comparison started, followed and stopped.

import Foundation
import LinkRecords
import TestKit
import Testing

@testable import Core

private let zone = DrawingZone(ownerZone: "Europe/Lisbon", orThisMacs: "UTC")
private let downSince = Time(Date(timeIntervalSince1970: 1_796_854_504))
private let facts = LinkFacts(hello: MadeUp.hello(["link", "watch", "models", "operations"]))

private let models: ReadState<ModelListReturns> = .loaded(
    ModelsMadeUp.models([
        Model(
            name: "made-up-local", label: "Made-Up Local 9B", onThisMac: true, priced: false,
            up: true, thinking: []),
        Model(
            name: "made-up-second", onThisMac: true, priced: false, up: false,
            downSince: downSince, thinking: []),
        Model(name: "made-up-paid", onThisMac: false, priced: true, keySet: true, thinking: []),
    ]))

private func compared(_ comparisons: [ModelComparison]) -> ReadState<ModelComparedReturns> {
    .loaded(ModelComparedReturns(comparisons: comparisons, atPos: 2))
}

private let comparison = ModelComparison(
    model: "made-up-second", against: "made-up-local", ranAt: downSince,
    rows: [
        ComparisonRow(measure: "first_word_seconds", tried: 0.9, inUse: 1.25, unit: "seconds"),
        ComparisonRow(measure: "made_up_measure", tried: 1_200, unit: "made-up units"),
    ],
    requirementsMet: 3, requirements: 4, verdict: "worse")

@MainActor private func testPage(
    _ read: ReadState<ModelComparedReturns>,
    presses: ModelTestPresses = ModelTestPresses(
        acts: nil), operations: [OperationId: LinkOperation] = [:]
) -> ModelTestState {
    modelTestState(
        ModelTestInputs(
            state: .serving, models: models, compared: read, facts: facts,
            operations: operations, zone: zone),
        presses: presses)
}

@MainActor @Test func aModelIsShownByThePlainNameItsSettingsGiveIt() {
    let gone = ModelComparison(
        model: "made-up-gone", against: "made-up-local", ranAt: downSince, rows: [],
        requirementsMet: 0, requirements: 0, verdict: "worse")
    let shown = testPage(compared([gone]))
    // A model the settings no longer list has no plain name to give.
    #expect(shown.choices.last?.shown == RecordText("made-up-gone"))
    guard case .shown(let last) = shown.comparison else {
        Issue.record("no comparison")
        return
    }
    #expect(last.against == RecordText("Made-Up Local 9B"))
}

@MainActor @Test func theNewestComparisonIsPickedAndReadMeasureByMeasure() {
    let shown = testPage(compared([comparison]))
    #expect(
        shown.choices.map(\.shown) == [
            RecordText("Made-Up Local 9B"), RecordText("made-up-second"),
        ])
    #expect(shown.picked == 1)
    guard case .shown(let last) = shown.comparison else {
        Issue.record("no comparison")
        return
    }
    #expect(last.requirements == "3 of 4")
    #expect(last.verdict == .words("Worse than the model in use"))
    #expect(last.rows[0].measure == .words("Wait for its first word"))
    #expect(last.rows[0].tried.number == "0.9")
    #expect(last.rows[0].inUse.number == "1.3")
    #expect(last.rows[1].measure == .notKnown(RecordText("made_up_measure", look: .mono)))
    #expect(last.rows[1].tried.number == "1,200")
    #expect(last.rows[1].inUse.number == nil)
}

@MainActor @Test func aModelNeverComparedSaysSo() {
    let presses = ModelTestPresses(acts: nil)
    presses.pick(testPage(compared([comparison])).choices[0])
    #expect(testPage(compared([comparison]), presses: presses).comparison == .none)
    #expect(testPage(.loading).comparison == .loading)
}

@MainActor @Test(.timeLimit(.minutes(1))) func theComparisonStartedCanBeStopped() async {
    let rig = ActRig(capabilities: ["link", "models", "operations"])
    let farEnd = await rig.link.connect()
    let presses = ModelTestPresses(acts: rig.runner)
    let second = testPage(compared([comparison]), presses: presses).choices[1]
    async let started: Void = presses.start(second)
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("model.compare"))
    let id = OperationId(rawValue: "made-up-op")
    let running = LinkOperation(
        id: id, startedBy: "model.compare", state: .running, startedAt: downSince)
    await farEnd.write(
        resultLine(callNumber(line), ModelCompareReturns(operation: running, atPos: 5)))
    await started
    let shown = testPage(compared([]), presses: presses, operations: [id: running])
    #expect(shown.work == .running(part: nil, line: nil))
    #expect(shown.stop == .yes)
    async let stopped: Void = presses.stop()
    let cancel = await sentCall(farEnd)
    guard case .object(let params) = cancel["params"] else {
        Issue.record("no params")
        return
    }
    #expect(cancel["method"] == .string("operation.cancel"))
    #expect(params["operation"] == .string("made-up-op"))
    await farEnd.write(resultLine(callNumber(cancel), OperationCancelReturns(atPos: 6)))
    await stopped
}
