// A job's limits page: the most a run used beside each limit, limits fitted
// to that record, the record's other counts, and picks that always show the
// job's own setting.

import LinkRecords
import Testing
import Words

@testable import Core

private func use(
    counted: Int, most: RunUse = RunUse(steps: 9, seconds: 72, cost: 20_000),
    unpriced: Int = 0, firstLooks: Int = 0, nothingNew: Int = 0
) -> JobUseReturns {
    JobUseReturns(
        counted: counted, most: most, typical: RunUse(steps: 5, seconds: 40, cost: 10_000),
        unpriced: unpriced, firstLooks: firstLooks, nothingNew: nothingNew, atPos: 1)
}

@Test func eachLimitStandsBesideTheMostARunUsed() {
    let facts = jobUseFacts(use(counted: 60, firstLooks: 61, nothingNew: 59))
    #expect(
        facts.lead.text
            == "What one run may use before it is stopped, beside the most any of its last"
            + " 60 runs used.")
    #expect(facts.steps == "Its largest run used 9")
    #expect(facts.time == "Its largest run took 1 min 12 s")
    #expect(facts.cost == "Its largest run cost $0.02")
    #expect(facts.fitted == JobLimits(steps: 15, seconds: 120, cost: 50_000))
    #expect(
        facts.counts.map { "\($0.name.text): \($0.value.text)" } == [
            "Runs added up: 60", "Looked first: 61 times", "Skipped, as nothing was new: 59 times",
        ])
}

@Test func aRecordWithUnpricedRunsSaysSoAndNoRunsMeansNoFit() {
    let unpriced = jobUseFacts(use(counted: 1, unpriced: 1, nothingNew: 1))
    #expect(unpriced.cost == "Its largest priced run cost $0.02")
    #expect(unpriced.lead.text.hasSuffix(" of its last 1 run used."))
    #expect(
        unpriced.counts.map(\.value.text) == ["1", "Once", "1"])
    let none = jobUseFacts(use(counted: 0))
    #expect(none.fitted == nil)
    #expect(none.steps == nil)
    #expect(none.counts.isEmpty)
}

@Test func fittedLimitsHaveRoomAndNeverFallToNothing() {
    #expect(
        jobsFitted(RunUse(steps: 0, seconds: 0, cost: 0))
            == JobLimits(steps: 5, seconds: 60, cost: 50_000))
    #expect(
        jobsFitted(RunUse(steps: 20, seconds: 600, cost: 400_000))
            == JobLimits(steps: 30, seconds: 900, cost: 600_000))
    #expect(
        jobsLimitsWords(JobLimits(steps: 15, seconds: 120, cost: 50_000))
            == "15 steps, 2 minutes, $0.05")
    #expect(jobsLimitsWords(JobLimits(cost: 50_000)) == "$0.05")
    #expect(jobsLimitsWords(JobLimits()) == "Same as Settings")
}

@Test func aPickAlwaysHoldsTheJobsOwnSetting() {
    let catchUp = jobsChoices(jobsCatchUpChoices, holding: 6, words: jobsCatchUp)
    #expect(jobsChosen(6, in: catchUp) == "Run up to 6 hours late")
    #expect(jobsChoices(jobsCatchUpChoices, holding: 12, words: jobsCatchUp) == jobsCatchUpChoices)
    let steps = jobsChoices(jobsStepsChoices, holding: 15) { jobsSteps($0 ?? 0) }
    #expect(jobsChosen(15, in: steps) == "15 steps")
    let one = jobsChoices(jobsStepsChoices, holding: 1) { jobsSteps($0 ?? 0) }
    #expect(jobsChosen(1, in: one) == "1 step")
    #expect(jobsChosen(nil, in: steps) == "Same as Settings")
    #expect(jobsChosen(.newsOrProblem, in: jobsTellingChoices) == "Only news or a problem")
    #expect(jobsChosen(1, in: jobsWaitChoices) == "1 hour")
}
