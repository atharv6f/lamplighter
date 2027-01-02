// The home page's quiet line while the model on this Mac does not answer and
// the paid model does the rest. What a job on this Mac has read is never given
// to a paid model by itself, so such a job waits. The line names the one due
// next, which will not run unless the model is back by then.

import Foundation
import LinkRecords
import Words

/// The line, from the jobs as the list read gives them, or nil when no job
/// kept on this Mac that is on has a time to come.
public func jobsWaitingForThisMac(_ jobs: [Job], now: Date, zone: DrawingZone) -> JobsLine? {
    let waiting = jobs.filter { $0.keptHere && $0.enabled && $0.nextDue != nil }
        .sorted { ($0.nextDue?.date ?? now) < ($1.nextDue?.date ?? now) }
    guard let next = waiting.first, let due = next.nextDue else { return nil }
    let name = JobsLine([.record(RecordText(next.id.rawValue))])
    let when = jobsWhen(due.date, now: now, zone: zone)
    let wait: AppWords = " won't happen unless that model is back by then."
    guard waiting.count > 1 else {
        return name + " uses the model on this Mac. Its next run, " + when + "," + wait
    }
    let others = waiting.count - 1
    return name + " and " + countWords(others)
        + (others == 1 ? " other job" : " other jobs")
        + " use the model on this Mac. The next run, " + when + "," + wait
}
