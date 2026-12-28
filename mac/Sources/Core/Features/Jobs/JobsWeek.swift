// The jobs page's week: a row for each job and a cell for each day from Monday
// to Sunday, with a dot where the job ran or is to run. A day's dot is amber
// when any of its runs still needs the owner, so the week shows which job to
// open. What a run found is on the timeline and on the job's page.

import Foundation
import LinkRecords
import Words

/// The week that today is in.
public struct JobsWeek: Sendable, Equatable {
    /// "Dec 7 to Dec 13".
    public let span: AppWords
    /// Its days, from Monday.
    public let days: [JobsWeekDay]
    /// The jobs that ran or are to run in it.
    public let rows: [JobsWeekRow]

    /// The dots the week explains under it. That a time was skipped is rare,
    /// so it is explained only in a week that has one.
    public var explained: [JobsDot] {
        let anySkipped = rows.contains { $0.cells.contains(.skipped) }
        return [.done, .needsYou, .coming] + (anySkipped ? [.skipped] : [])
    }
}

/// The head of one day's column.
public struct JobsWeekDay: Sendable, Equatable {
    /// "Mon".
    public let name: AppWords
    /// "7".
    public let number: AppWords
    /// Whether it is today.
    public let isToday: Bool
}

/// A job's week.
public struct JobsWeekRow: Sendable, Equatable {
    /// The job, which the row opens.
    public let job: JobId
    /// Its name.
    public let name: RecordText
    /// When it runs: "Weekdays at 9:00 AM".
    public let when: JobsLine
    /// How it stands on each day from Monday, or nil on a day with no run.
    public let cells: [JobsDot?]
}

/// The week's rows, or where their reads stand.
public enum JobsWeekState: Sendable, Equatable {
    case loading
    case failed(ReadFailure)
    case loaded(JobsWeek)
}

/// The read of the week's occurrences, from the start of its Monday.
public func jobsWeekParams(now: Date, zone: DrawingZone) -> JobRunsParams {
    JobRunsParams(from: Time(jobsWeekDays(now, in: zone)[0]))
}

/// The week from `job.list` and the pages of `jobsWeekParams`. It is not drawn
/// until every page is read: a day whose runs are still to be read would look
/// like a day the job didn't run.
public func jobsWeekState(
    list: ReadState<JobListReturns>, week: ReadState<PagedList<JobRunsReturns>>, now: Date,
    zone: DrawingZone
) -> JobsWeekState {
    switch (list, week.whole()) {
    case (.failed(let failure), _), (_, .failed(let failure)): .failed(failure)
    case (.loaded(let answer), .loaded(let pages)):
        .loaded(jobsWeek(answer.jobs, pages, now: now, zone: zone))
    default: .loading
    }
}

private func jobsWeek(
    _ jobs: [Job], _ pages: [JobRunsReturns], now: Date, zone: DrawingZone
) -> JobsWeek {
    let days = jobsWeekDays(now, in: zone)
    let today = jobsStartOfDay(now, in: zone)
    let runs = Dictionary(
        pages.flatMap(\.runs).map { ($0.id, $0) }, uniquingKeysWith: { _, newer in newer })
    let ran = Dictionary(
        grouping: pages.flatMap(\.occurrences).filter { !$0.job.rehearsal }, by: \.job.job)
    let rows = jobs.map { job in
        let dots = Dictionary(grouping: ran[job.id] ?? []) {
            jobsStartOfDay($0.dueAt.date, in: zone)
        }.mapValues { jobsDayDot($0, runs: runs) }
        return JobsWeekRow(
            job: job.id, name: jobsName(job.id), when: jobsSchedule(job, ownerZone: zone),
            cells: days.map { day in
                dots[day] ?? (jobsIsDue(job, on: day, now: now, zone: zone) ? .coming : nil)
            })
    }
    return JobsWeek(
        span: dayAndMonth(days[0], in: zone) + " to " + dayAndMonth(days[6], in: zone),
        days: days.map {
            JobsWeekDay(
                name: jobsShortWeekday($0, in: zone), number: jobsDayNumber($0, in: zone),
                isToday: $0 == today)
        },
        rows: rows.filter { $0.cells.contains { $0 != nil } })
}

/// The one dot of a day the job was due on: that a run needs the owner comes
/// before that one is at work, and that before the ones that are done. A time
/// that was skipped shows only when no other ran that day.
private func jobsDayDot(_ occurrences: [Occurrence], runs: [RunId: Run]) -> JobsDot? {
    let dots = occurrences.map { jobsDot($0, run: $0.run.flatMap { runs[$0] }) }
    return [.needsYou, .working, .done, .skipped].first(where: dots.contains)
}

/// Whether the job is still to run on a day. Its next time is the service's
/// own; the days after that one come from its schedule.
private func jobsIsDue(_ job: Job, on day: Date, now: Date, zone: DrawingZone) -> Bool {
    guard job.enabled, let next = job.nextDue?.date else { return false }
    // A time that passed while the app waits for the job to start is today's.
    let first = jobsStartOfDay(max(next, now), in: zone)
    guard day > first else { return day == first }
    if let starts = job.starts, starts.count > 1 {
        return starts.contains { jobsStartFalls($0, on: day, zone: zone) }
    }
    guard job.once == nil else { return false }
    guard job.everyMinutes == nil, let days = job.days, !days.isEmpty else { return true }
    return days.contains(jobsWeekday(day, in: zone))
}

/// Whether one of a job's several starts comes on a day. Nobody knows on which
/// day new email comes, so that start marks none.
private func jobsStartFalls(_ start: JobStart, on day: Date, zone: DrawingZone) -> Bool {
    switch start {
    case .times(let at): at.days.contains(jobsWeekday(day, in: zone))
    case .every: true
    case .once(let once): once.at.hasPrefix(jobsDate(day, in: zone))
    case .email, .unknown: false
    }
}

private func jobsWeekday(_ day: Date, in zone: DrawingZone) -> Weekday {
    let week: [Weekday] = [.sun, .mon, .tue, .wed, .thu, .fri, .sat]
    return week[jobsWeekdayIndex(day, in: zone)]
}

/// "2026-12-07", as a job's one time begins.
private func jobsDate(_ day: Date, in zone: DrawingZone) -> String {
    var calendar = Calendar(identifier: .gregorian)
    calendar.timeZone = zone.zone
    let parts = calendar.dateComponents([.year, .month, .day], from: day)
    return String(format: "%04d-%02d-%02d", parts.year!, parts.month!, parts.day!)
}

/// The starts of the seven days of the week that holds the moment, from
/// Monday.
private func jobsWeekDays(_ moment: Date, in zone: DrawingZone) -> [Date] {
    var calendar = Calendar(identifier: .gregorian)
    calendar.timeZone = zone.zone
    let today = calendar.startOfDay(for: moment)
    let sinceMonday = (jobsWeekdayIndex(moment, in: zone) + 6) % 7
    // By the calendar, not by 24 hours: a day the clocks change on is an hour
    // shorter or longer.
    return (0..<7).map { calendar.date(byAdding: .day, value: $0 - sinceMonday, to: today)! }
}

private func jobsDayNumber(_ day: Date, in zone: DrawingZone) -> AppWords {
    var calendar = Calendar(identifier: .gregorian)
    calendar.timeZone = zone.zone
    return "\(calendar.component(.day, from: day))"
}
