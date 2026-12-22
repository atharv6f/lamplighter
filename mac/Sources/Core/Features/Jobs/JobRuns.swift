// A job's runs, as its page lists them: one row for each time it ran or did
// not run for a reason the owner should see, newest first, and one folded
// row per day for the times it looked and found nothing new or was skipped,
// so a job that looks every two hours does not fill the page with them.

import Foundation
import LinkRecords
import Words

/// One row of a job's runs.
public struct JobRunRow: Sendable, Equatable {
    /// When: "Today 09:00", "Tue 21:00", or the day alone for a folded row.
    public let when: AppWords
    /// What happened.
    public let text: JobRunText
    /// How it went, for a row of a run.
    public let outcome: JobsOutcome?
    /// The chat of its run, which the row opens: the run's steps and its
    /// reply, which for a reply kept on the Mac is the only place it shows.
    /// None for a time that had no run, and for a day's skipped times.
    public let chat: SessionId?
}

/// What a row of a job's runs says.
public enum JobRunText: Sendable, Equatable {
    /// The run's own line, in the service's words.
    case run(MarkedText)
    /// The app's words, for a time with no run or a run with no line.
    case words(AppWords)
}

/// The rows of a job's runs, from the occurrences as the list read them,
/// newest first. A rehearsal is left out: it has its own page.
public func jobRunRows(
    _ occurrences: [Occurrence], runs: [Run], now: Date, zone: DrawingZone
) -> [JobRunRow] {
    let runsById = Dictionary(runs.map { ($0.id, $0) }) { first, _ in first }
    var rows: [JobRunRow] = []
    for day in jobRunDays(occurrences.filter { !$0.job.rehearsal }, zone: zone) {
        for occurrence in day where occurrence.state != .skipped {
            let run = occurrence.run.flatMap { runsById[$0] }
            rows.append(
                JobRunRow(
                    when: jobsWhenPast(occurrence.dueAt.date, now: now, zone: zone),
                    text: jobRunText(occurrence, run: run),
                    outcome: jobRunOutcome(occurrence, run: run), chat: occurrence.session))
        }
        let skipped = day.filter { $0.state == .skipped }
        if let first = skipped.first {
            rows.append(
                JobRunRow(
                    when: jobsDayPast(first.dueAt.date, now: now, zone: zone),
                    text: .words(jobRunsSkipped(skipped, zone: zone)), outcome: nil, chat: nil))
        }
    }
    return rows
}

/// The occurrences split by the owner's day they were due on, keeping the
/// order they came in.
private func jobRunDays(_ occurrences: [Occurrence], zone: DrawingZone) -> [[Occurrence]] {
    var days: [[Occurrence]] = []
    var dayStart: Date?
    for occurrence in occurrences {
        let start = jobsStartOfDay(occurrence.dueAt.date, in: zone)
        if start == dayStart {
            days[days.count - 1].append(occurrence)
        } else {
            days.append([occurrence])
            dayStart = start
        }
    }
    return days
}

/// How one time the job was due went, as its row's mark says it. A pass
/// counts as verified only from a check that verifies. A time with no run
/// has none.
func jobRunOutcome(_ occurrence: Occurrence, run: Run?) -> JobsOutcome? {
    let repairs = jobRunRepairs(occurrence.tries)
    switch occurrence.state {
    case .running: return JobsOutcome(.work, "Running")
    case .waiting: return JobsOutcome(.needs, "Needs you")
    case .failed: return JobsOutcome(.fail, "Failed" + repairs)
    case .deliveryFailed: return JobsOutcome(.fail, "Not delivered")
    case .expired: return JobsOutcome(.unknown, "Closed unanswered")
    case .refused: return JobsOutcome(.unknown, "Did not run")
    case .ok: return jobRunPassed(run?.verdict, repairs: repairs)
    default: return nil
    }
}

private func jobRunPassed(_ verdict: Verdict?, repairs: AppWords) -> JobsOutcome {
    guard let verdict, verdict.outcome == .pass else {
        return JobsOutcome(.unknown, "Could not be checked")
    }
    if verdict.strength == .verifies { return JobsOutcome(.pass, "Verified" + repairs) }
    // The check a job gets when it has none of its own says nothing of the
    // work, so its pass is not called one.
    return verdict.check == builtInCheck
        ? JobsOutcome(.light, "Done" + repairs)
        : JobsOutcome(.light, ResultWords.passedItsCheck + repairs)
}

/// ", after 1 repair" when a run took more than one try. A failed check
/// gets repairs, and each is one more try.
private func jobRunRepairs(_ tries: Int) -> AppWords {
    switch tries {
    case ...1: ""
    case 2: ", after 1 repair"
    default: ", after " + countWords(tries - 1) + " repairs"
    }
}

/// What a time that ran or was refused says: the run's own line when it
/// has one, the app's words otherwise.
func jobRunText(_ occurrence: Occurrence, run: Run?) -> JobRunText {
    if let detail = run?.detail { return .run(detail) }
    switch occurrence.state {
    case .running: return .words("Running now.")
    case .waiting: return .words("Waiting for your answer.")
    case .expired: return .words("It asked you a question, and nobody answered in time.")
    case .deliveryFailed: return .words("It ran, and its reply could not be delivered.")
    case .refused: return .words(jobRunRefused(occurrence.reason))
    default: return .words("It ran.")
    }
}

/// Why a time was not started, in words.
private func jobRunRefused(_ reason: String?) -> AppWords {
    switch reason {
    case "check_missing": "Not run: its check is missing."
    case "local_model_down": "Not run: the model on this Mac was not running."
    case "connector_missing": "Not run: a connector it uses is not set up."
    case "connector_held_back": "Not run: a connector it uses is held back."
    case "sign_in_needed": "Not run: a connector it uses needs you to sign in again."
    default: "Not run."
    }
}

/// The skipped times of one day, in one line: "Looked 4 times and found
/// nothing new, so no run started. The 01:00 and 03:00 times were skipped
/// while the Mac was asleep or off."
func jobRunsSkipped(_ skipped: [Occurrence], zone: DrawingZone) -> AppWords {
    let lookedNothingNew = skipped.filter { $0.reason == "nothing_new" }.count
    var sentences: [AppWords] = []
    if lookedNothingNew == 1 {
        sentences.append("Looked once and found nothing new, so no run started.")
    } else if lookedNothingNew > 1 {
        sentences.append(
            "Looked " + countWords(lookedNothingNew)
                + " times and found nothing new, so no run started.")
    }
    for (reason, why) in jobRunsSkipReasons {
        let times = skipped.filter { $0.reason == reason }.reversed().map {
            clockTime($0.dueAt.date, in: zone)
        }
        guard !times.isEmpty else { continue }
        let which: AppWords = times.count == 1 ? " time was" : " times were"
        sentences.append("The " + jobsWordList(Array(times)) + which + " skipped" + why + ".")
    }
    let others = skipped.filter { !jobRunsKnownSkips.contains($0.reason ?? "") }.count
    if others > 0 {
        sentences.append(
            countWords(others) + (others == 1 ? " time was" : " times were") + " skipped.")
    }
    return AppWords.joined(sentences, separator: " ")
}

/// Why a time was skipped, after "The 01:00 time was skipped", in the
/// order a folded row says them.
private let jobRunsSkipReasons: [(String, AppWords)] = [
    ("collapsed", " while the Mac was asleep or off"),
    ("overlap", ", because a run was still going"),
    ("too_late", ", because it was too late to catch up"),
    ("you", ", as you asked"),
]

private let jobRunsKnownSkips: Set<String> = Set(["nothing_new"] + jobRunsSkipReasons.map(\.0))
