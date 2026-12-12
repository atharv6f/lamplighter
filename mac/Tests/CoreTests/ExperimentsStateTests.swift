// The book of experiments: each row's day, what it found and cost, the
// gate's word for it, and the pages still to read.

import LinkRecords
import Testing
import Words

@testable import Core

private func experiment(_ id: String, outcome: String?, set: String = "dev") -> Experiment {
    Experiment(
        id: id, plannedAt: Time(skillsAt("2026-12-05T09:00:00Z")),
        what: modelText("release-notes against the version in use"), set: set, outcome: outcome,
        up: outcome == nil ? nil : 4, down: outcome == nil ? nil : 0,
        same: outcome == nil ? nil : 14, cost: 1_250_000)
}

private func book(_ pages: [ExperimentListReturns], more: MorePages) throws -> ExperimentsState {
    experimentsState(.loaded(PagedList(pages: pages, more: more)), zone: skillsLondon)
}

@Test func eachExperimentSaysItsDayWhatItFoundAndItsCost() throws {
    let state = try book(
        [
            ExperimentListReturns(
                experiments: [
                    experiment("exp-1", outcome: "keep", set: "held_out"),
                    experiment("exp-2", outcome: nil),
                ], next: Cursor(rawValue: "page-2"), atPos: 5)
        ], more: .ready)
    guard case .shown(let rows) = state.book else {
        Issue.record("the book is not shown")
        return
    }
    #expect(rows[0].when == "5 Dec")
    #expect(
        rows[0].detail
            == "On held-back tasks. 4 tasks better, none worse, 14 the same. Cost $1.25.")
    #expect(rows[0].outcome == .words("Kept by the gate"))
    #expect(rows[0].verdict == .passed)
    // One the gate has not decided has no word yet.
    #expect(rows[1].detail == "Cost $1.25.")
    #expect(rows[1].outcome == nil)
    #expect(rows[1].verdict == .unclear)
    #expect(state.more == .ready)
}

@Test func everyPageReadIsInTheBookInOrder() throws {
    let state = try book(
        [
            ExperimentListReturns(experiments: [experiment("exp-1", outcome: "reject")], atPos: 5),
            ExperimentListReturns(experiments: [experiment("exp-2", outcome: "keep")], atPos: 5),
        ], more: .end)
    guard case .shown(let rows) = state.book else {
        Issue.record("the book is not shown")
        return
    }
    #expect(rows.map(\.id) == ["exp-1", "exp-2"])
    #expect(rows[0].outcome == .words("Rejected by the gate"))
    #expect(rows[0].verdict == .failed)
    #expect(state.more == .end)
}

@Test func aBookNotYetReadIsLoading() {
    #expect(experimentsState(.loading, zone: skillsLondon).book == .loading)
}

@Test func anOpenedExperimentListsEachTaskItChangedAsTheBenchWroteIt() {
    let answer = ExperimentGetReturns(
        experiment: experiment("exp-1", outcome: "keep"), rows: [],
        changedTasks: [ChangedTask(task: "dates-in-titles", before: "fail", after: "pass")],
        atPos: 5)
    #expect(
        experimentTasks(.loaded(answer))
            == .shown([
                ExperimentsTask(
                    task: RecordText("dates-in-titles", look: .mono),
                    before: RecordText("fail", look: .mono), after: RecordText("pass", look: .mono))
            ]))
    #expect(experimentTasks(.failed(.notReadable)) == .failed(.notReadable))
}

@Test func aRunWithNoPriceSaysNothingOfItsCost() throws {
    let free = Experiment(
        id: "exp-free", plannedAt: Time(skillsAt("2026-12-03T09:00:00Z")),
        what: modelText("The model on this Mac, one request a minute"), set: "dev")
    let state = try book([ExperimentListReturns(experiments: [free], atPos: 5)], more: .end)
    guard case .shown(let rows) = state.book else {
        Issue.record("the book is not shown")
        return
    }
    #expect(rows[0].detail == "")
}
