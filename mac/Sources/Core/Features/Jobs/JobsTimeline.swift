// The jobs page's timeline: one line down the page with a dot for each run.
// Today's runs come first with what each found, then the time it is now, then
// what is still to come, day by day. A job that looks every two hours and
// finds nothing would fill the page, so only its last quiet look is a row, and
// tomorrow's repeats of today share one.

import Foundation
import LinkRecords
import Words

/// A day of the timeline, with its rows in the order of the clock.
public struct JobsTimelineDay: Sendable, Equatable {
    /// "Today", "Tomorrow", or "Sunday, Dec 27".
    public let title: AppWords
    /// Its rows.
    public let rows: [JobsTimelineRow]
    /// Whether any row is a job's, and not only the time it is now.
    public var hasJobs: Bool {
        rows.contains { if case .now = $0 { false } else { true } }
    }
}

/// A row of the timeline.
public enum JobsTimelineRow: Sendable, Equatable {
    /// A job's run, or the next one it is due for.
    case run(JobsTimelineRun)
    /// The time it is now, between what ran and what is to come.
    case now(AppWords)
    /// Tomorrow's jobs that run at the same times as today, from the first
    /// one's time, with their names in one line.
    case again(at: AppWords, line: JobsLine)
}

/// One run on the timeline.
public struct JobsTimelineRun: Sendable, Equatable {
    /// The job.
    public let job: JobId
    /// What the row opens: the job at this run's result, or for a run to come
    /// at its newest one.
    public let opens: Route
    /// The time it was or is due: "9:00 AM".
    public let at: AppWords
    /// The job's name.
    public let name: RecordText
    /// What it found, what stopped it, or for a run to come what it does.
    public let said: JobsSaid
    /// How often it runs: "Weekdays".
    public let often: AppWords
    /// Its dot.
    public let dot: JobsDot
}

/// The line under a job's name.
public enum JobsSaid: Sendable, Equatable {
    /// The app's words, a record's text, or both.
    case line(JobsLine)
    /// What an open question asks.
    case question(QuestionHeading)
}

/// How a run stands, as its dot shows it. The line beside it says it too.
public enum JobsDot: Sendable, Hashable {
    case done, needsYou, working, coming, skipped

    /// What the dot means, where no line beside it says so: under the week,
    /// and in a day of it for VoiceOver.
    public var words: AppWords {
        switch self {
        case .done: "Done"
        case .needsYou: "Needs you"
        case .working: "Running"
        case .coming: "Coming"
        case .skipped: "Skipped"
        }
    }
}

/// What the timeline is made from.
struct JobsTimelineFacts {
    /// The jobs in force, the one set up first coming first.
    let jobs: [Job]
    /// Today's occurrences, and the last run of each that ran.
    let occurrences: [Occurrence]
    let runs: [RunId: Run]
    /// The open questions, by the job that asks.
    let questions: [JobId: Question]
    /// The runs at work, by their job.
    let working: [JobId: Working]
    let now: Date
    let zone: DrawingZone
}

extension JobsTimelineFacts {
    /// The jobs in force with today's pages of `job.runs`, and what is open and
    /// at work in the store. A job asks one question at a time.
    @MainActor init(
        jobs: [Job], today: [JobRunsReturns], store: Store, now: Date, zone: DrawingZone
    ) {
        self.init(
            jobs: jobs, occurrences: today.flatMap(\.occurrences),
            runs: Dictionary(
                today.flatMap(\.runs).map { ($0.id, $0) }, uniquingKeysWith: { _, newer in newer }),
            questions: Dictionary(
                store.openQuestions.values.compactMap { asked in
                    asked.job.map { ($0.job, asked) }
                }, uniquingKeysWith: { first, _ in first }),
            working: Dictionary(
                (store.status?.working ?? []).compactMap { work in
                    work.job.map { ($0.job, work) }
                }, uniquingKeysWith: { first, _ in first }),
            now: now, zone: zone)
    }
}

/// The timeline: today, with a row for now, and each later day a job is next
/// due on. A paused job is due on none.
func jobsTimeline(_ facts: JobsTimelineFacts) -> [JobsTimelineDay] {
    let ran = jobsRanToday(facts)
    let coming = facts.jobs.filter(\.enabled).compactMap { job in
        job.nextDue.map { (job: job, due: $0.date) }
    }.sorted { $0.due < $1.due }
    let byDay = Dictionary(grouping: coming) {
        max(0, jobsDaysApart(from: facts.now, to: $0.due, in: facts.zone))
    }
    let today =
        ran.map { JobsTimelineRow.run($0.row) } + [.now(clockTime(facts.now, in: facts.zone))]
        + (byDay[0] ?? []).map { .run(jobsComingRun($0.job, due: $0.due, zone: facts.zone)) }
    let later = byDay.keys.filter { $0 > 0 }.sorted().compactMap { days in
        byDay[days].map { due in
            JobsTimelineDay(
                title: jobsDayTitle(due[0].due, days: days, zone: facts.zone),
                rows: jobsComingRows(due, repeatsOf: days == 1 ? ran : [], zone: facts.zone))
        }
    }
    return [JobsTimelineDay(title: "Today", rows: today)] + later
}

/// Today's runs worth a row, oldest first. Each run that did something, asks
/// or failed has one. Of the times a job looked and found nothing new, or was
/// skipped, only its newest has one, and only when nothing came after it.
private func jobsRanToday(_ facts: JobsTimelineFacts) -> [(due: Date, row: JobsTimelineRun)] {
    var ran: [(due: Date, row: JobsTimelineRun)] = []
    for job in facts.jobs {
        let mine = facts.occurrences.filter { $0.job.job == job.id && !$0.job.rehearsal }
            .sorted { $0.dueAt.date > $1.dueAt.date }
        for (index, occurrence) in mine.enumerated() {
            let run = occurrence.run.flatMap { facts.runs[$0] }
            if index > 0, jobsWasQuiet(occurrence, run: run) { continue }
            ran.append(
                (occurrence.dueAt.date, jobsRanRun(job, occurrence, run: run, facts: facts)))
        }
    }
    return ran.sorted { $0.due < $1.due }
}

/// Whether a time the job was due gave the owner nothing to read.
private func jobsWasQuiet(_ occurrence: Occurrence, run: Run?) -> Bool {
    occurrence.state == .skipped
        || occurrence.state == .ok && run?.jobEnding?.ending == .nothingNew
}

private func jobsRanRun(
    _ job: Job, _ occurrence: Occurrence, run: Run?, facts: JobsTimelineFacts
) -> JobsTimelineRun {
    JobsTimelineRun(
        job: job.id, opens: .job(job.id, result: occurrence.key),
        at: clockTime(occurrence.dueAt.date, in: facts.zone), name: jobsName(job.id),
        said: jobsSaid(
            occurrence, run: run, question: facts.questions[job.id], working: facts.working[job.id]),
        often: jobsOften(job), dot: jobsDot(occurrence, run: run))
}

/// A run that failed, waits, was refused or said it couldn't finish needs the
/// owner. One that ended without a pass from its check is done: that it was
/// not checked is on the job's page and in Activity. A time that was missed, or
/// that the owner called off, did not run, so it is not done; one where the job
/// looked and found nothing new is.
func jobsDot(_ occurrence: Occurrence, run: Run?) -> JobsDot {
    switch occurrence.state {
    case .running: .working
    case .ok: run?.jobEnding?.ending == .couldNotFinish ? .needsYou : .done
    case .skipped: occurrence.reason == "nothing_new" ? .done : .skipped
    case .refused where occurrence.reason == "called_off": .skipped
    default: .needsYou
    }
}

/// What a run of today says: its question or its step while it is open, then
/// what it found.
private func jobsSaid(
    _ occurrence: Occurrence, run: Run?, question: Question?, working: Working?
) -> JobsSaid {
    switch occurrence.state {
    case .waiting:
        return question.map { .question($0.heading) } ?? .line(jobsFound(occurrence, run: run))
    case .running:
        return .line(JobsLine(working.map { "Running, step \($0.step)" } ?? "Running"))
    default: return .line(jobsFound(occurrence, run: run))
    }
}

/// What a time the job was due came to: how the job went in its own words, or
/// the app's words where it said none.
func jobsFound(_ occurrence: Occurrence, run: Run?) -> JobsLine {
    if let account = signInAwaited(occurrence) {
        return JobsLine("Needs a new sign-in to ") + account.name
    }
    if occurrence.state == .waiting { return JobsLine("Needs your answer") }
    if occurrence.state == .skipped { return JobsLine(jobsSkipped(occurrence.reason)) }
    if occurrence.state == .ok, let said = run?.jobEnding {
        let headline = JobsLine([.record(RecordText(said.headline.text))])
        return said.ending == .couldNotFinish
            ? JobsLine("Couldn't finish. ") + headline : headline
    }
    if occurrence.state == .failed {
        guard let why = jobRunFailedWhy(run) else { return JobsLine("Failed") }
        return JobsLine("Failed. ") + JobsLine([.record(RecordText(why.text))])
    }
    return JobsLine(jobRunWords(occurrence))
}

/// A run still to come: what the job was asked to do, as the owner wrote it.
private func jobsComingRun(_ job: Job, due: Date, zone: DrawingZone) -> JobsTimelineRun {
    JobsTimelineRun(
        job: job.id, opens: .job(job.id), at: clockTime(due, in: zone), name: jobsName(job.id),
        said: .line(JobsLine([.record(RecordText(job.brief.text))])), often: jobsOften(job),
        dot: .coming)
}

/// A later day's rows. Two jobs or more that were due today at the same time
/// share the first row, since a second day of them tells the owner nothing.
private func jobsComingRows(
    _ due: [(job: Job, due: Date)], repeatsOf ran: [(due: Date, row: JobsTimelineRun)],
    zone: DrawingZone
) -> [JobsTimelineRow] {
    let again = due.filter { next in
        ran.contains { $0.row.job == next.job.id && $0.row.at == clockTime(next.due, in: zone) }
    }
    guard again.count > 1 else {
        return due.map { .run(jobsComingRun($0.job, due: $0.due, zone: zone)) }
    }
    let repeated = Set(again.map(\.job.id))
    let names = jobsList(again.map { JobsLine([.record(jobsName($0.job.id))]) })
    return [
        .again(at: clockTime(again[0].due, in: zone), line: names + ", at the same times as today")
    ]
        + due.filter { !repeated.contains($0.job.id) }.map {
            .run(jobsComingRun($0.job, due: $0.due, zone: zone))
        }
}

/// A job's name in words, from the id it was set up under: "Inbox digest".
public func jobsName(_ job: JobId) -> RecordText {
    RecordText(ToolNames.readable(job.rawValue))
}
