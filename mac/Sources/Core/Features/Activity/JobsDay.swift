// The day hour by hour, behind "The whole day" under Up next: every time a
// job was due on the owner's day and how it went, then what is still to
// come, with a line at now when the day is today. It is the same day as the
// board, read by the clock, from one `job.day` answer. How a run's check
// went comes from the store, which holds the runs the stream told.

import Foundation
import LinkRecords
import Words

/// The day's rows, in the order of the clock.
public struct JobsDayState: Sendable, Equatable {
    /// The times already due, oldest first.
    public let past: [JobsDayRow]
    /// Whether the line at now is drawn, between the past and what is to
    /// come: only on today.
    public let showsNow: Bool
    /// What is still due, soonest first.
    public let upcoming: [JobsDayRow]
}

/// One due time of a job on the day.
public struct JobsDayRow: Sendable, Equatable, Identifiable {
    /// Stays the same while the row shows the same time.
    public let id: String
    /// "09:00".
    public let at: AppWords
    /// The job.
    public let job: JobId
    /// Its dot; none for a time still to come.
    public let mark: ActivityMark?
    /// How it went; empty for a time still to come.
    public let line: ActivityLine
    /// Whether the line is said strongly: it failed, it waits for the owner,
    /// or it runs now.
    public let strong: Bool
}

/// The day for `job.day`'s answer.
@MainActor public func jobsDayState(
    _ answer: JobDayReturns, day: ActivityDayChoice, store: Store, now: Date,
    zone: DrawingZone
) -> JobsDayState {
    let past = answer.occurrences.sorted { $0.dueAt.date < $1.dueAt.date }.map {
        jobsDayRow($0, store: store, zone: zone)
    }
    let upcoming = answer.upcoming.sorted { $0.at.date < $1.at.date }.map { due in
        JobsDayRow(
            id: "due \(due.job.job.rawValue) \(due.at.text)",
            at: clockTime(due.at.date, in: zone), job: due.job.job, mark: nil,
            line: .words(""), strong: false)
    }
    return JobsDayState(
        past: past,
        showsNow: activityDaysFromToday(day.noon, now: now, in: zone) == 0,
        upcoming: upcoming)
}

/// The page's title: "Wednesday, hour by hour".
public func jobsDayTitle(_ day: ActivityDayChoice, zone: DrawingZone) -> AppWords {
    activityLongWeekday(day.noon, in: zone) + ", hour by hour"
}

@MainActor private func jobsDayRow(_ occurrence: Occurrence, store: Store, zone: DrawingZone)
    -> JobsDayRow
{
    let run = occurrence.run.flatMap { store.runs[$0] }
    let (mark, line) = jobsDayHow(occurrence, run: run, zone: zone)
    return JobsDayRow(
        id: occurrence.key.rawValue, at: clockTime(occurrence.dueAt.date, in: zone),
        job: occurrence.job.job, mark: mark, line: line,
        strong: [.failed, .waiting, .running].contains(occurrence.state))
}

/// How a due time went, as a dot and a line: "Skipped. A later time ran in
/// its place.", "Ran late, at 06:14. Verified", "Failed after 2 repairs".
func jobsDayHow(_ occurrence: Occurrence, run: Run?, zone: DrawingZone)
    -> (ActivityMark, ActivityLine)
{
    let reason = occurrence.reason.flatMap { ActivityWords.occurrenceReason[$0] }
    switch occurrence.state {
    case .ok:
        let check = run.map(activityCheck)
        // A catch-up can run the day after the time was due, and then says
        // its day.
        let late: AppWords? =
            occurrence.late
            ? "Ran late, at "
                + activityMoment(occurrence.claimedAt.date, now: occurrence.dueAt.date, in: zone)
                + "." : nil
        // "Ran late" already says that it ran.
        let how = late != nil && check?.1 == ActivityWords.ran ? nil : check?.1
        let words = [late, how].compactMap { $0 }
        return (
            check?.0 ?? .idle,
            .words(words.isEmpty ? ActivityWords.ran : AppWords.joined(words, separator: " "))
        )
    case .skipped where occurrence.reason == activityNothingNew:
        return (.idle, .words(reason ?? ""))
    case .failed:
        let repairs = occurrence.tries - 1
        return (
            .fail,
            .words(
                repairs > 0 ? ActivityWords.failedAfter(repairs) : ActivityWords.failed)
        )
    case .waiting:
        return (.needs, .words(ActivityWords.waitingForYou))
    case .running:
        return (.work, .words(ActivityWords.runningNow))
    default:
        let state = ActivityWords.occurrenceState.shown(occurrence.state)
        let mark: ActivityMark = occurrence.state == .deliveryFailed ? .unknown : .idle
        return (mark, .said(activityMissedLine(state, at: [], reason: occurrence.reason)))
    }
}
