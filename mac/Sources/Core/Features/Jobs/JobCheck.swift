// A job's check, as its page draws it: what its last try on planted answers
// found and what a pass from it is worth, each planted case with how the
// check did on it, and the check whole. Trying it again is long work in the
// service; its result is the check with what the new try found, shown in
// place of the one read before.

import Foundation
import LinkRecords
import Observation
import Words

/// What a job's check page draws.
public struct JobCheckFacts: Sendable, Equatable {
    /// "The check for bills-reminder".
    public let title: JobsLine
    /// What its last try found, and what a pass from it is worth.
    public let lead: AppWords
    /// The planted wrong answers, each caught or missed.
    public let wrong: [JobCheckCase]
    /// "4 of 5 caught".
    public let wrongNote: AppWords?
    /// The planted right answers, each passed or failed.
    public let right: [JobCheckCase]
    /// "2 of 2 passed".
    public let rightNote: AppWords?
    /// The check, whole.
    public let text: MarkedText
}

/// One planted case, and how the check did on it.
public struct JobCheckCase: Sendable, Equatable {
    /// What was planted, in the service's words.
    public let name: RecordText
    /// "Caught", "Missed", "Passed" or "Failed".
    public let outcome: JobsOutcome
}

/// "The check for bills-reminder".
public func jobCheckTitle(_ job: JobId) -> JobsLine {
    JobsLine("The check for ") + JobsLine([.record(jobsName(job))])
}

extension Job {
    /// Whether a check of its own says how its runs went. A coding job's
    /// repository has tests that do.
    public var hasItsOwnCheck: Bool { repo == nil && check != builtInCheck }
}

/// What judges the runs of a job with no check of its own, or nil when it has
/// one to read.
public func jobCheckNone(_ job: Job) -> AppWords? {
    if job.repo != nil { return "Its repository's tests check its runs." }
    guard job.check == builtInCheck else { return nil }
    return "It has no check of its own, so its runs aren't checked."
}

/// The page's facts, for the job that uses the check.
public func jobCheckFacts(_ check: Check, job: JobId) -> JobCheckFacts {
    let wrong = check.planted.filter(\.wrong)
    let right = check.planted.filter { !$0.wrong }
    return JobCheckFacts(
        title: jobCheckTitle(job),
        lead: jobCheckLead(check),
        wrong: wrong.map { jobCheckCase($0, caught: "Caught", missed: "Missed") },
        wrongNote: wrong.isEmpty
            ? nil
            : countWords(wrong.filter(\.caught).count) + " of " + countWords(wrong.count)
                + " caught",
        right: right.map { jobCheckCase($0, caught: "Passed", missed: "Failed") },
        rightNote: right.isEmpty
            ? nil
            : countWords(right.filter(\.caught).count) + " of " + countWords(right.count)
                + " passed",
        text: check.text)
}

/// What a pass from the check is worth, after what its last try found.
private func jobCheckLead(_ check: Check) -> AppWords {
    guard let found = jobsPlantedLine(check.planted) else {
        return "It has not been tried on planted answers yet. Until it is, a pass from it reads"
            + " \"Check passed\"."
    }
    if check.strength == .verifies {
        return found + " A pass from it reads \"Verified\"."
    }
    if check.measured == .tooStrict {
        return found + " It failed a right one, so it can't fail a run. A pass from it reads"
            + " \"Check passed\"."
    }
    return found
        + " Until it catches every wrong one and passes every right one, a pass from it reads"
        + " \"Check passed\"."
}

private func jobCheckCase(_ planted: PlantedCase, caught: AppWords, missed: AppWords)
    -> JobCheckCase
{
    JobCheckCase(
        name: RecordText(planted.name),
        outcome: planted.caught ? JobsOutcome(.pass, caught) : JobsOutcome(.fail, missed))
}

/// Where a try of the check stands.
public enum JobCheckTryStage: Sendable, Equatable {
    /// No try was started on this page.
    case idle
    /// The service is trying it, as the long work says.
    case trying(LinkOperation)
    /// The try ended with the check as it now counts.
    case tried(Check)
    /// The try failed, with the service's reason.
    case failed(ErrorData?)
}

/// Trying a job's check again on its planted answers.
@MainActor @Observable public final class JobCheckTry {
    /// The act that starts the try. None on the reader, which takes no act.
    public let trying: ActControl<CheckTryParams, CheckTryReturns>?
    @ObservationIgnored private let store: Store
    /// The long work of the try, as its act gave it.
    private var started: LinkOperation?

    /// The try of the source whose store and act runner these are.
    public init(store: Store, acts: ActRunner?) {
        self.store = store
        trying = acts?.control(for: Calls.checkTry)
    }

    /// Where the try stands: the long work as the store now has it, which
    /// the stream keeps up to date, or as the act gave it until then.
    public var stage: JobCheckTryStage {
        guard let started else { return .idle }
        let work = store.operations[started.id] ?? started
        switch work.state {
        case .done:
            guard let check = jobsResult(of: work, as: Check.self) else { return .failed(nil) }
            return .tried(check)
        case .failed: return .failed(work.failure)
        default: return .trying(work)
        }
    }

    /// The check the page draws: the one the try gave once it ended, else
    /// the one read.
    public func shown(_ read: Check) -> Check {
        if case .tried(let check) = stage, check.id == read.id { return check }
        return read
    }

    /// "Try it again": the service tries the check on its planted answers.
    public func tryAgain(_ check: Check) async {
        guard let trying, !isTrying else { return }
        await trying.press(CheckTryParams(check: check.id))
        if let operation = trying.result?.operation { started = operation }
    }

    private var isTrying: Bool {
        if case .trying = stage { return true }
        return false
    }
}
