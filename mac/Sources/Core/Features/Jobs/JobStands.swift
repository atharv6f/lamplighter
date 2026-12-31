// Where a job stands, in a few words and a line under them: on its card on the
// page of jobs, and at the top of its own page. The job's runs keep the words.
// When the last one went wrong they are older than it, so the line says that it
// did.

import Foundation
import LinkRecords
import Words

/// Where a job stands.
struct JobStands: Equatable {
    /// In a few words.
    let headline: JobsLine
    /// The line under them, when there is more to say.
    let line: JobsLine?

    /// A job with no time behind it.
    static let notRunYet = JobStands(headline: JobsLine("Hasn't run yet"), line: nil)
}

/// The last time of a job that is over, with its run if it had one.
struct JobLastResult {
    let occurrence: Occurrence
    let run: Run?

    /// Whether it tells of something and the owner has not opened it. One that
    /// went wrong is no news: it is said on its own.
    var isNews: Bool { jobResultIsNews(occurrence, run: run) }
}

/// Where the job stands, from what its runs kept and how the last one went. Nil
/// when it kept nothing and no last one is given.
func jobStands(_ job: Job, last: JobLastResult?) -> JobStands? {
    let kept = job.standing.map { standing in
        JobStands(
            headline: recorded(standing.headline), line: standing.line.map(recorded))
    }
    // The run that wrote the words has nothing to add to them.
    let later = last.flatMap { last in
        job.standing.map { last.occurrence.dueAt.date > $0.dueAt.date } ?? true ? last : nil
    }
    guard let later else { return kept }
    if let wrong = wentWrong(later) {
        return kept.map { JobStands(headline: $0.headline, line: wrong.headline) } ?? wrong
    }
    if let said = later.run?.jobEnding {
        return JobStands(headline: recorded(said.headline), line: nil)
    }
    return kept ?? JobStands(headline: JobsLine("It ran"), line: nil)
}

/// That the time went wrong, over why. Nil for one that went well, and for one
/// the owner called off.
private func wentWrong(_ last: JobLastResult) -> JobStands? {
    let occurrence = last.occurrence
    switch occurrence.state {
    case .failed:
        return JobStands(
            headline: JobsLine("The last run failed"), line: jobRunFailedWhy(last.run).map(recorded)
        )
    case .refused where occurrence.reason != "called_off":
        return JobStands(
            headline: JobsLine("Didn't run last time"), line: JobsLine(jobRunWords(occurrence)))
    case .expired:
        return JobStands(
            headline: JobsLine("Stopped, waiting for your answer"),
            line: JobsLine(jobRunWords(occurrence)))
    case .ok where last.run?.jobEnding?.ending == .couldNotFinish:
        return JobStands(
            headline: JobsLine(NeedsYouWords.runUnfinished),
            line: (last.run?.jobEnding?.headline).map(recorded))
    default: return nil
    }
}

private func recorded(_ text: MarkedText) -> JobsLine {
    JobsLine([.record(RecordText(text.text))])
}

/// Whether the job has nothing left to do: the owner ended it, its last day is
/// over, or it was for one time and that is past.
func jobIsOver(_ job: Job, now: Date, zone: DrawingZone) -> Bool {
    if job.endedAt != nil { return true }
    if let last = job.until?.date.flatMap({ jobsDate($0, in: zone) }),
        jobsDaysApart(from: last, to: now, in: zone) > 0
    {
        return true
    }
    return job.enabled && job.nextDue == nil && jobRunsOnce(job)
}

/// Whether the job has a time or several, and none of them comes round again.
func jobRunsOnce(_ job: Job) -> Bool {
    guard let starts = job.starts else { return job.once != nil }
    return starts.allSatisfy { if case .once = $0 { true } else { false } }
}

/// "Paused", with the day it goes on again when it has one: "Paused until
/// Monday".
func jobPaused(_ job: Job, now: Date, zone: DrawingZone) -> AppWords {
    guard let day = job.pausedUntil.flatMap({ jobsDate($0, in: zone) }),
        jobsDaysApart(from: now, to: day, in: zone) > 0
    else { return "Paused" }
    return "Paused until " + jobsDayInSentence(day, now: now, zone: zone)
}

/// When the job runs next: "Next: tomorrow 7:30 AM". New email comes at no
/// known time, so a job it starts says that instead.
func jobNextRun(_ job: Job, now: Date, zone: DrawingZone) -> JobsLine? {
    if let next = job.nextDue {
        return JobsLine("Next: " + jobsWhen(next.date, now: now, zone: zone))
    }
    return job.enabled && jobsStartsOnEmail(job) ? JobsLine("Runs when new email arrives") : nil
}
