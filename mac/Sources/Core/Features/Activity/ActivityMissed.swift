// The page behind Didn't run: every time a job was due this week and did
// not run as planned, with the reason, newest first. Today's times come
// first under their own label. It reads `job.runs` from the start of the
// owner's day six days ago, a page at a time, and keeps only the times that
// did not run as planned; a job that is not listed ran on time.

import Foundation
import LinkRecords
import Words

/// What `job.runs` is asked for: every job's times since the start of the
/// owner's day six days ago. It stays the same all day, so the page keeps
/// one list.
public func activityMissedParams(now: Date, in zone: DrawingZone) -> JobRunsParams {
    JobRunsParams(from: Time(activityWeekStart(now: now, in: zone)))
}

/// The page's rows, in two groups, from the pages of `job.runs` read so far.
public struct ActivityMissedState: Sendable, Equatable {
    /// Today's times.
    public let today: [ActivityMissedRow]
    /// The six days before.
    public let earlier: [ActivityMissedRow]
    /// Whether more of the week is still to read, so the list's end is not
    /// yet the week's.
    public let more: MorePages
}

/// One time a job did not run as planned.
public struct ActivityMissedRow: Sendable, Equatable, Identifiable {
    /// The occurrence's key.
    public let id: String
    /// When: "06:14" today, "Tue 07:30" earlier.
    public let when: AppWords
    /// The job's name.
    public let job: JobId
    /// What happened: "skipped", "ran late".
    public let what: ShownValue
    /// Why, when the record says: "A later time ran in its place."
    public let why: ActivityLine?
}

/// The page for what the list has read so far. A list that could not be
/// read is `.failed` in the read state, which the view shows.
public func activityMissedState(
    _ list: PagedList<JobRunsReturns>, now: Date, zone: DrawingZone
) -> ActivityMissedState {
    let rows = list.pages.flatMap(\.occurrences).filter(activityRanNotAsPlanned)
    let isToday = { (occurrence: Occurrence) in
        activityDaysFromToday(activityMissedMoment(occurrence).date, now: now, in: zone) == 0
    }
    let row = { (occurrence: Occurrence) in missedRow(occurrence, now: now, zone: zone) }
    return ActivityMissedState(
        today: rows.filter(isToday).map(row), earlier: rows.filter { !isToday($0) }.map(row),
        more: list.more)
}

/// Whether a due time did not run as planned: it was skipped, not run,
/// closed unanswered or not delivered, or it ran late. A failed run is not
/// here: it waits in Needs you. A time skipped because the job's first look
/// found nothing new went as planned. A state this app does not know is
/// shown, since the app cannot say it ran.
public func activityRanNotAsPlanned(_ occurrence: Occurrence) -> Bool {
    switch occurrence.state {
    case .ok: occurrence.late
    case .skipped: occurrence.reason != activityNothingNew
    case .running, .waiting, .failed: false
    default: true
    }
}

/// The reason of a time skipped because the job's first look found nothing
/// new, which is how such a job is meant to run.
let activityNothingNew = "nothing_new"

/// The moment a row is listed at: when a late time ran, else when it was
/// due.
private func activityMissedMoment(_ occurrence: Occurrence) -> Time {
    occurrence.state == .ok && occurrence.late ? occurrence.claimedAt : occurrence.dueAt
}

private func missedRow(_ occurrence: Occurrence, now: Date, zone: DrawingZone)
    -> ActivityMissedRow
{
    let late = occurrence.state == .ok && occurrence.late
    // A catch-up can run the next day, so the due time says its day when it
    // is not today's.
    let due = activityMoment(occurrence.dueAt.date, now: now, in: zone)
    let reason = occurrence.reason.map { reason -> ActivityLine in
        ActivityWords.occurrenceReason[reason].map { .words($0) }
            ?? .said([.value(RecordText(reason, look: .mono))])
    }
    return ActivityMissedRow(
        id: occurrence.key.rawValue,
        when: activityMoment(activityMissedMoment(occurrence).date, now: now, in: zone),
        job: occurrence.job.job,
        what: late
            ? .words(ActivityWords.ranLate)
            : ActivityWords.occurrenceStateInRow.shown(occurrence.state),
        why: late ? .words("It was due at \(due).") : reason)
}
