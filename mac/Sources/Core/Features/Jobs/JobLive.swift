// A job's run, followed while it works: since when it runs, each call it has
// made in the app's own words for the call's label, the one at work now, its
// check still to come, and what it has used against the job's limits. The
// service's status names the run's chat and its step; the chat's timeline
// gives the calls.

import Foundation
import LinkRecords
import Words

/// Where one line of the live run stands.
public enum JobLiveStepState: Sendable, Equatable {
    /// A call that has ended.
    case done
    /// What the run is doing now.
    case now
    /// What comes after the run: its check.
    case next
}

/// One line of the live run.
public struct JobLiveStep: Sendable, Equatable {
    /// What it did or does: "Searched work/invoices: 12 files".
    public let line: JobsLine
    /// Where it stands.
    public let state: JobLiveStepState
}

/// The live run's box.
public struct JobLiveFacts: Sendable, Equatable {
    /// "Running now, since 2:15 PM".
    public let since: AppWords
    /// Its calls in order, what it does now, then its check.
    public let steps: [JobLiveStep]
    /// "Step 3 of 10. 1 minute of its 5. No money spent."
    public let used: AppWords
    /// The run to stop, once the timeline has named it.
    public let run: RunId?
}

/// The facts of the job's run at work, from the status's entry for it, the
/// job, and its chat's items and runs as the timeline gave them.
public func jobLiveFacts(
    _ working: Working, job: Job, items: [Item], runs: [Run], now: Date, zone: DrawingZone
) -> JobLiveFacts {
    let run = runs.last { $0.state != .ended } ?? runs.max { $0.startedAt.date < $1.startedAt.date }
    let calls = items.compactMap { item -> StepItem? in
        guard case .step(let step) = item, step.run == run?.id else { return nil }
        return step
    }
    var steps = calls.map(jobLiveStep)
    if !steps.contains(where: { $0.state == .now }) {
        steps.append(JobLiveStep(line: JobsLine("Working out the next step"), state: .now))
    }
    steps.append(JobLiveStep(line: JobsLine("Then its check"), state: .next))
    return JobLiveFacts(
        since: "Running now, since " + clockTime(working.since.date, in: zone),
        steps: steps,
        used: jobLiveUsed(working, limits: job.limits, cost: run?.totals?.cost, now: now),
        run: run?.id)
}

/// The box before the chat's timeline is read, or when it could not be:
/// since when it runs and what it has used, with the run to stop as the
/// stream last named it, so Stop never waits on the timeline.
public func jobLiveFactsUnread(
    _ working: Working, job: Job, openRun: RunId?, now: Date, zone: DrawingZone
) -> JobLiveFacts {
    JobLiveFacts(
        since: "Running now, since " + clockTime(working.since.date, in: zone), steps: [],
        used: jobLiveUsed(working, limits: job.limits, cost: nil, now: now), run: openRun)
}

/// The job's run at work, as the service's status names it. While there is
/// one, the job's page offers Stop and not "Run now".
public func jobWorking(_ job: JobId, in status: Status?) -> Working? {
    status?.working.first { $0.job?.job == job }
}

/// The open run of a session at work, as the stream last told it: the run
/// a Stop pressed before the timeline is read stops. None once it ended.
@MainActor public func jobLiveOpenRun(_ session: SessionId, in store: Store) -> RunId? {
    guard let run = store.sessions[session]?.run, store.runs[run]?.state != .ended else {
        return nil
    }
    return run
}

/// A call that is at work, or waits on the owner, is the run's now.
private func jobLiveStep(_ call: StepItem) -> JobLiveStep {
    let atWork = call.state == .running || call.state == .asking
    let target = call.target.map { JobsLine([.record(RecordText($0.text))]) }
    let name = atWork ? jobLiveAtWork(call, target: target) : jobLiveDone(call, target: target)
    return JobLiveStep(line: name, state: atWork ? .now : .done)
}

/// "Editing notes.md", or the tool's name for a label this app does not know.
private func jobLiveAtWork(_ call: StepItem, target: JobsLine?) -> JobsLine {
    let name = jobLiveName(StepWords.atWork(label: call.label, tool: call.tool))
    guard let target else { return name }
    return name + " " + target
}

/// "Searched work/invoices: 12 files" for a label this app knows, with a
/// target; otherwise the label's done words, or the tool's name.
private func jobLiveDone(_ call: StepItem, target: JobsLine?) -> JobsLine {
    guard let verb = StepWords.verb(label: call.label), let target else {
        return jobLiveName(StepWords.done(label: call.label, tool: call.tool))
    }
    let line = JobsLine(verb) + " " + target
    guard let size = call.size, let counted = StepWords.size(label: call.label, size: size) else {
        return line
    }
    return line + ": " + JobsLine(counted)
}

private func jobLiveName(_ name: StepName) -> JobsLine {
    switch name {
    case .words(let words): JobsLine(words)
    case .tool(let tool): JobsLine([.record(tool)])
    }
}

/// "Step 3 of 10. 1 minute of its 5. No money spent.", or "Step 3. 1 minute."
/// for a job with no limits of its own. The money is left out while the
/// timeline has not given the run's totals.
func jobLiveUsed(_ working: Working, limits: JobLimits, cost: Money?, now: Date) -> AppWords {
    let minutes = max(0, Int(now.timeIntervalSince(working.since.date)) / 60)
    let worked: AppWords =
        minutes == 0
        ? "Under a minute" : countWords(minutes) + (minutes == 1 ? " minute" : " minutes")
    let ofItsTime = limits.seconds.map { " of its " + countWords(max(1, $0 / 60)) } ?? ""
    let ofItsSteps = limits.steps.map { " of " + countWords($0) } ?? ""
    let step: AppWords =
        "Step " + countWords(working.step) + ofItsSteps + ". " + worked + ofItsTime + "."
    guard let cost else { return step }
    return step + (cost == 0 ? " No money spent." : " " + moneyWords(cost) + " spent.")
}
