// What the jobs pages say of one time a job was due: how its run went, the
// run's own line, why no run started, and several skipped times in one line, so
// a job that looks every two hours does not fill a page with them.

import Foundation
import LinkRecords
import Words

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
        : JobsOutcome(.light, ResultWords.checkPassed + repairs)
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

/// What a time the job was due came to: how the job went in its own words, or
/// the app's words where it said none.
func jobsFound(_ occurrence: Occurrence, run: Run?) -> JobsLine {
    if let account = signInAwaited(occurrence) {
        return JobsLine("Needs a new sign-in to ") + account.name
    }
    if occurrence.state == .waiting { return JobsLine("Needs your answer") }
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

/// Why a run failed: what ended it, or what its check found. A run that ended
/// on its own has no detail, so only its check says why it failed.
func jobRunFailedWhy(_ run: Run?) -> MarkedText? {
    run?.detail ?? run?.verdict?.evidence.first?.text
}

/// What a time with no line of its own says.
func jobRunWords(_ occurrence: Occurrence) -> AppWords {
    switch occurrence.state {
    case .running: return "Running now."
    case .waiting:
        return signInAwaited(occurrence) == nil
            ? "Waiting for your answer." : "Waiting for you to sign in again."
    case .expired: return "It asked you a question, and nobody answered in time."
    case .deliveryFailed: return "It ran, and its reply could not be delivered."
    case .refused: return jobRunRefused(occurrence.reason)
    default: return "It ran."
    }
}

/// Why a time was not started, in words.
private func jobRunRefused(_ reason: String?) -> AppWords {
    switch reason {
    case "check_missing": "Not run: its check is missing."
    case "skill_missing": "Not run: the skill it works by isn't in use."
    case "repo_missing": "Not run: the repository it codes in isn't in your settings."
    case "model_missing": "Not run: the model it uses isn't one it can use now."
    case "local_model_down": "Not run: the model on this Mac was not running."
    case "connector_missing": "Not run: a connector it uses is not set up."
    case "connector_held_back": "Not run: a connector it uses is held back."
    case "sign_in_needed": "Not run: a connector it uses needs you to sign in again."
    case "called_off": "Not run: you paused, ended or removed the job."
    default: "Not run."
    }
}

/// The skipped times of one day, in one line: "Looked 4 times and found
/// nothing new, so no run started. The 1:00 AM and 3:00 AM times were skipped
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

/// Why a time was skipped, after "The 1:00 AM time was skipped", in the
/// order a folded row says them.
private let jobRunsSkipReasons: [(String, AppWords)] = [
    ("collapsed", " while the Mac was asleep or off"),
    ("overlap", ", because a run was still going"),
    ("too_late", ", because it was too late to catch up"),
    ("you", ", as you asked"),
]

private let jobRunsKnownSkips: Set<String> = Set(["nothing_new"] + jobRunsSkipReasons.map(\.0))
