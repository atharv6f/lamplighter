// When a job runs, in words: "Weekdays at 07:30", "Mondays and Wednesdays at
// 09:00", "Every 2 hours, when a page has changed". The times of day are the
// job's own strings, as the jobs file writes them, so they are drawn as the
// record's text. A job whose zone is not the owner's says its zone, since
// its times are in it.

import LinkRecords
import Words

/// When the job runs, without what is next.
public func jobsSchedule(_ job: Job, ownerZone: DrawingZone) -> JobsLine {
    var line = jobsRhythm(job)
    if let look = job.firstLook {
        line =
            line
            + (look.addresses.isEmpty
                ? ", when something has changed" : ", when a page has changed")
    }
    if job.zone != ownerZone.zone.identifier, job.everyMinutes == nil {
        line = line + JobsLine([.words(" ("), .record(RecordText(job.zone)), .words(")")])
    }
    return line
}

/// The days and times, the interval, or the one time.
private func jobsRhythm(_ job: Job) -> JobsLine {
    if let minutes = job.everyMinutes {
        return JobsLine(jobsInterval(minutes))
    }
    if let once = job.once {
        return JobsLine([.words("Once, at "), .record(RecordText(once))])
    }
    let times = (job.times ?? []).map { JobsLine([.record(RecordText($0))]) }
    guard !times.isEmpty else { return JobsLine("No time set") }
    return JobsLine(jobsDays(job.days)) + " at " + jobsList(times)
}

/// How often the job runs, without its times: "Weekdays", "Every 2 hours".
func jobsOften(_ job: Job) -> AppWords {
    if let minutes = job.everyMinutes { return jobsInterval(minutes) }
    return job.once == nil ? jobsDays(job.days) : "Once"
}

/// "Every 2 hours", "Every hour", "Every 30 minutes".
func jobsInterval(_ minutes: Int) -> AppWords {
    if minutes == 60 { return "Every hour" }
    if minutes > 60, minutes % 60 == 0 { return "Every \(minutes / 60) hours" }
    if minutes == 1 { return "Every minute" }
    return "Every \(minutes) minutes"
}

/// The days a job runs on: "Every day", "Weekdays", "Weekends", or the days
/// named, as "Mondays and Wednesdays".
func jobsDays(_ days: [Weekday]?) -> AppWords {
    let week: [Weekday] = [.mon, .tue, .wed, .thu, .fri, .sat, .sun]
    guard let days, !days.isEmpty else { return "Every day" }
    let set = Set(days)
    if set == Set(week) { return "Every day" }
    if set == Set(week.prefix(5)) { return "Weekdays" }
    if set == Set(week.suffix(2)) { return "Weekends" }
    // In the week's order, whatever order the jobs file wrote them in.
    let named = week.filter(set.contains).map(jobsDayName)
    let unknown = days.filter { !week.contains($0) }.map { _ in jobsUnknownDay }
    return jobsWordList(named + unknown)
}

/// A day, plural, as a schedule says it: "Mondays".
private func jobsDayName(_ day: Weekday) -> AppWords {
    switch day {
    case .mon: "Mondays"
    case .tue: "Tuesdays"
    case .wed: "Wednesdays"
    case .thu: "Thursdays"
    case .fri: "Fridays"
    case .sat: "Saturdays"
    default: "Sundays"
    }
}

/// A day this app does not know, which a newer service could send.
private let jobsUnknownDay: AppWords = "a day this app does not know"

/// "A", "A and B", "A, B and C".
func jobsWordList(_ words: [AppWords]) -> AppWords {
    guard let last = words.last else { return "" }
    guard words.count > 1 else { return last }
    return AppWords.joined(Array(words.dropLast()), separator: ", ") + " and " + last
}

/// The same list for lines: "07:30", "07:30 and 18:00".
public func jobsList(_ lines: [JobsLine]) -> JobsLine {
    guard let last = lines.last else { return JobsLine([]) }
    guard lines.count > 1 else { return last }
    return JobsLine.joined(Array(lines.dropLast()), separator: ", ") + " and " + last
}
