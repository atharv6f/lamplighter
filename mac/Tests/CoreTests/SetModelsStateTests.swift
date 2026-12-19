// The models page and "Try another model": the local page when only the
// model on this Mac does the work, the paid switch choosing between the two
// choices that start on this Mac, a comparison read measure by measure, and
// the comparison started, followed and stopped.

import Foundation
import LinkRecords
import TestKit
import Testing

@testable import Core

private let facts = LinkFacts(hello: MadeUp.hello(["link", "watch", "models", "operations"]))
private let zone = DrawingZone(ownerZone: "Europe/Lisbon", orThisMacs: "UTC")
private let downSince = Time(Date(timeIntervalSince1970: 1_796_854_504))

private func models(_ choice: RouteChoice?, keySet: Bool = true) -> ReadState<ModelListReturns> {
    .loaded(
        ModelListReturns(
            models: [
                Model(
                    name: "made-up-local", label: "Made-Up Local 9B", onThisMac: true,
                    priced: false, up: true),
                Model(
                    name: "made-up-second", onThisMac: true, priced: false, up: false,
                    downSince: downSince),
                Model(name: "made-up-paid", onThisMac: false, priced: true, keySet: keySet),
            ],
            choice: choice, routes: [:], movedUp: 0, rev: Rev(rawValue: "made-up-rev"),
            atPos: 2))
}

@MainActor private func page(_ read: ReadState<ModelListReturns>) -> SetModelsState {
    setModelsState(
        SetModelsInputs(
            state: .serving, models: read, facts: facts, zone: zone, modelTestOpens: true,
            secretAddOpens: true),
        presses: SetModelsPresses(acts: nil))
}

private func listed(_ state: SetModelsState) -> SetModelsListed? {
    if case .listed(let listed) = state.shown { return listed }
    return nil
}

@MainActor @Test func onlyThisMacsModelIsTheLocalPage() {
    #expect(listed(page(models(.thisMacOnly)))?.usesPaid == false)
    #expect(listed(page(models(.thisMacFirst)))?.usesPaid == true)
    #expect(listed(page(models(.paidOnly)))?.usesPaid == true)
    #expect(listed(page(models(nil)))?.choice == nil)
}

@MainActor @Test func theModelsOnThisMacSayWhetherTheyAnswer() {
    let local = listed(page(models(.thisMacFirst)))?.onThisMac
    #expect(
        local == [
            SetModelsLocal(name: RecordText("Made-Up Local 9B"), answer: .answering),
            SetModelsLocal(
                name: RecordText("made-up-second"),
                answer: .notAnswering(since: clockTime(downSince.date, in: zone))),
        ])
}

@MainActor @Test func theKeysRowFollowsThePaidModel() {
    #expect(listed(page(models(.thisMacFirst, keySet: false)))?.keySet == false)
    #expect(listed(page(models(.thisMacFirst)))?.keySet == true)
    #expect(page(.loading).shown == .loading)
    #expect(page(.failed(.noAnswer)).shown == .couldNotRead)
}

@MainActor @Test(.timeLimit(.minutes(1))) func thePaidSwitchChoosesBetweenTheTwoThatStartHere()
    async
{
    for (on, sent) in [(true, "this_mac_first"), (false, "this_mac_only")] {
        let rig = ActRig(capabilities: ["link", "models"])
        let farEnd = await rig.link.connect()
        let presses = SetModelsPresses(acts: rig.runner)
        async let chosen: Void = presses.usePaid(
            on, shownRev: Rev(rawValue: "made-up-rev"), stillAsShown: { true })
        let line = await sentCall(farEnd)
        guard case .object(let params) = line["params"] else {
            Issue.record("no params")
            return
        }
        #expect(line["method"] == .string("model.choose"))
        #expect(params["choice"] == .string(sent))
        #expect(params["rev"] == .string("made-up-rev"))
        await farEnd.write(resultLine(callNumber(line), ModelChooseReturns(atPos: 4)))
        await chosen
    }
}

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
            state: .serving, models: models(.thisMacFirst), compared: read, facts: facts,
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
