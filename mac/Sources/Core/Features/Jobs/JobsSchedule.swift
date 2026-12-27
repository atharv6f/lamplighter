// When a job runs, in words: "Weekdays at 7:30 AM", "Mondays and Wednesdays at
// 9:00 AM", "Every 2 hours, when a page has changed". A job whose zone is not
// the owner's says its zone, since its times are in it. A job that starts in
// several ways says each as a sentence of its own.

import LinkRecords
import Words

/// When the job runs, without what is next. `accounts` are the owner's accounts,
/// so that one of several of an app is said by name.
public func jobsSchedule(
    _ job: Job, accounts: [Connector] = [], ownerZone: DrawingZone
) -> JobsLine {
    var line = jobsRhythm(job, accounts: accounts)
    if let look = job.firstLook {
        line =
            line
            + (look.addresses.isEmpty
                ? ", when something has changed" : ", when a page has changed")
    }
    if job.zone != ownerZone.zone.identifier, jobsHasLocalTime(job) {
        line = line + JobsLine([.words(" ("), .record(RecordText(job.zone)), .words(")")])
    }
    return line
}

/// The days and times, the interval, the one time, or each of its several starts.
func jobsRhythm(_ job: Job, accounts: [Connector] = []) -> JobsLine {
    if let starts = job.starts, starts.count > 1 || jobsStartsOnEmail(job) {
        return JobsLine.joined(
            starts.map { jobsStart($0, of: job, among: accounts) }, separator: ". ")
    }
    if let minutes = job.everyMinutes {
        return JobsLine(jobsInterval(minutes))
    }
    if let once = job.once {
        return JobsLine("Once, on ") + jobsOnceShown(once)
    }
    let times = (job.times ?? []).map(jobsTimeShown)
    guard !times.isEmpty else { return JobsLine("No time set") }
    return JobsLine(jobsDays(job.days)) + " at " + jobsList(times)
}

/// One of a job's several starts: "Fridays at 6:00 PM", "When new email arrives".
private func jobsStart(
    _ start: JobStart, of job: Job, among accounts: [Connector]
) -> JobsLine {
    switch start {
    case .times(let at):
        return JobsLine(jobsDays(at.days)) + " at " + jobsList(at.times.map(jobsTimeShown))
    case .every(let every): return JobsLine(jobsInterval(every.minutes))
    case .once(let once): return JobsLine("Once, on ") + jobsOnceShown(once.at)
    case .email(let email): return jobsEmailStart(email, of: job, among: accounts)
    case .unknown: return JobsLine("In a way this app does not know")
    }
}

/// "When new email arrives from larkspur.example", with the account when the job
/// uses several of the same service, so it is clear which one it means.
private func jobsEmailStart(
    _ start: EmailStart, of job: Job, among accounts: [Connector]
) -> JobsLine {
    var line = JobsLine("When new email arrives")
    let service = serviceOfAccount(start.account)
    let used = Set(job.connectorTools.compactMap(serverOfTool))
    if used.filter({ serviceOfAccount($0) == service }).count > 1 {
        let name = jobAccountName(start.account, among: accounts)
        line = line + " in " + JobsLine([.record(RecordText(name))])
    }
    guard !start.senders.isEmpty else { return line }
    return line + " from " + jobsList(start.senders.map { JobsLine([.record(RecordText($0))]) })
}

/// Whether new email starts the job, so it may run with no time of its own.
func jobsStartsOnEmail(_ job: Job) -> Bool {
    (job.starts ?? []).contains { if case .email = $0 { true } else { false } }
}

/// Whether the job starts at a time of its own zone.
private func jobsHasLocalTime(_ job: Job) -> Bool {
    guard let starts = job.starts else { return job.everyMinutes == nil }
    return starts.contains { start in
        switch start {
        case .times, .once: true
        default: false
        }
    }
}

/// How often the job runs, without its times: "Weekdays", "Every 2 hours".
func jobsOften(_ job: Job) -> AppWords {
    if let starts = job.starts, starts.count > 1 { return "Several ways" }
    if jobsStartsOnEmail(job) { return "On new email" }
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
    // In the week's order, whatever order they came in.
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

/// The same list for lines: "7:30 AM", "7:30 AM and 6:00 PM".
public func jobsList(_ lines: [JobsLine]) -> JobsLine {
    guard let last = lines.last else { return JobsLine([]) }
    guard lines.count > 1 else { return last }
    return JobsLine.joined(Array(lines.dropLast()), separator: ", ") + " and " + last
}
