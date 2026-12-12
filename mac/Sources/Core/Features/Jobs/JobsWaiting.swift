// The home page's quiet line while the model on this Mac does not answer and
// the paid model does the rest: private jobs wait, since a private job runs
// only on the model on this Mac. It names the private job due next, which
// will not run unless the model is back by then.

import Foundation
import LinkRecords
import Words

/// The line, from the jobs as the list read gives them, or nil when no
/// private job that is on has a time to come.
public func jobsPrivateWaiting(_ jobs: [Job], now: Date, zone: DrawingZone) -> JobsLine? {
    let waiting = jobs.filter { $0.private && $0.enabled && $0.nextDue != nil }
        .sorted { ($0.nextDue?.date ?? now) < ($1.nextDue?.date ?? now) }
    guard let next = waiting.first, let due = next.nextDue else { return nil }
    let name = JobsLine([.record(RecordText(next.id.rawValue))])
    let when = jobsWhen(due.date, now: now, zone: zone)
    let wait: AppWords = " will not start unless the model on this Mac is back by then."
    guard waiting.count > 1 else {
        return name + " is a private job. Its next run, " + when + "," + wait
    }
    let others = waiting.count - 1
    return name + " and " + countWords(others)
        + (others == 1 ? " other private job" : " other private jobs") + " wait. The next run, "
        + when + "," + wait
}
