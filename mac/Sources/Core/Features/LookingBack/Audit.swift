// The weekly audit, opened from the developer settings: the week's fixed sample of runs
// that passed, one at a time, each with what started it, the reply as it was
// delivered, what it changed and why its check passed it, for the owner to
// say whether it was in fact right. Under it, how often each check's passes
// were wrong, from every label so far. `audit.sample` gives it all.

import Foundation
import LinkRecords
import Words

/// The audit page.
public struct AuditState: Sendable, Equatable {
    /// What the page is for, and which run of the sample is shown.
    public let lead: AppWords
    /// The run to label, or why there is none.
    public let shown: AuditShown
    /// "So far": every check's passes, and how many were wrong. Empty
    /// before the first label.
    public let rates: [AuditRateRow]
}

/// What the audit's card shows.
public enum AuditShown: Sendable, Equatable {
    /// The first run of the sample with no label that the owner did not
    /// skip.
    case run(AuditRunFacts)
    /// Every run but the skipped ones has its label; the owner can see the
    /// skipped ones again.
    case skippedLeft(Int)
    /// Every run of the sample has its label.
    case allLabelled
    /// No run passed this week, so there is nothing to label.
    case empty
}

/// One run of the sample, as its card says it.
public struct AuditRunFacts: Sendable, Equatable {
    /// The run, which the label names.
    public let run: RunId
    /// The job's name, or the chat's.
    public let title: SubjectName
    /// When it started: "Tuesday 7:30 AM".
    public let when: AppWords
    /// What started it, when the service kept it.
    public let firstMessage: MarkedText?
    /// The reply as it was delivered.
    public let reply: MarkedText
    /// What it changed: "Nothing", "3 changes".
    public let changed: AppWords
    /// Why its check passed it.
    public let verdict: JobsLine
    /// What the check rests on, one line each. Empty when it gave nothing.
    public let evidence: [MarkedText]
}

/// One row of "So far".
public struct AuditRateRow: Sendable, Equatable, Identifiable {
    /// "all" for the first row, else "check " and the check's id, so a
    /// check named "all" is still a row of its own.
    public let id: String
    /// Which passes the row counts.
    public let name: SubjectName
    /// What the check shows, for the built-in one.
    public let about: AppWords?
    /// "2 wrong of 26".
    public let count: AppWords
    /// The range the true rate lies in, for one check's row.
    public let range: AppWords?
}

/// The audit page for `audit.sample`'s answer, with the runs the owner
/// skipped on this visit and those labelled on it. A label moves no mark the
/// sample follows, so the answer read before it still shows the run as
/// unlabelled until the page reads it again.
@MainActor public func auditState(
    _ answer: AuditSampleReturns, skipped: Set<RunId>, labelled: Set<RunId>, store: Store,
    now: Date, zone: DrawingZone
) -> AuditState {
    let runs = answer.runs.map { sampled in
        (sampled: sampled, isLabelled: sampled.label != nil || labelled.contains(sampled.run.id))
    }
    let index = runs.firstIndex { !$0.isLabelled && !skipped.contains($0.sampled.run.id) }
    let shown: AuditShown
    if let index {
        shown = .run(auditFacts(runs[index].sampled, store: store, now: now, zone: zone))
    } else if runs.isEmpty {
        shown = .empty
    } else {
        let left = runs.filter { !$0.isLabelled }.count
        shown = left > 0 ? .skippedLeft(left) : .allLabelled
    }
    var lead = LookingBackWords.auditLead
    if let index {
        lead = lead + " " + LookingBackWords.auditRunOf(index + 1, runs.count)
    }
    return AuditState(lead: lead, shown: shown, rates: auditRates(answer.rates))
}

@MainActor private func auditFacts(
    _ sampled: AuditRun, store: Store, now: Date, zone: DrawingZone
) -> AuditRunFacts {
    let run = sampled.run
    return AuditRunFacts(
        run: run.id,
        title: SubjectNames(store: store).title(job: run.job?.job, session: run.session),
        when: auditWhen(run.startedAt.date, now: now, in: zone),
        firstMessage: sampled.firstMessage, reply: sampled.reply,
        changed: run.changes == 0
            ? LookingBackWords.nothing : LookingBackWords.changes(run.changes),
        verdict: auditVerdict(run), evidence: run.verdict?.evidence.map(\.text) ?? [])
}

/// The day and time a sampled run started: "Tuesday 7:30 AM" in the last
/// week, else its date, since a sample can be of an earlier week.
func auditWhen(_ moment: Date, now: Date, in zone: DrawingZone) -> AppWords {
    switch daysFromToday(moment, now: now, in: zone) {
    case 0: LookingBackWords.today + " " + clockTime(moment, in: zone)
    case -6 ... -1: longWeekday(moment, in: zone) + " " + clockTime(moment, in: zone)
    default: dayAndTime(moment, in: zone)
    }
}

/// Why the check passed the run: the built-in check, or the run's own
/// check and whether it verifies. The sample never holds a run that did not
/// pass; one that came all the same says only that.
func auditVerdict(_ run: Run) -> JobsLine {
    guard let verdict = run.verdict, verdict.outcome == .pass else {
        return JobsLine(LookingBackWords.notPassed)
    }
    if verdict.check == builtInCheck {
        return JobsLine(LookingBackWords.passedBuiltIn)
    }
    let strength =
        verdict.strength == .verifies
        ? LookingBackWords.whichVerifies : LookingBackWords.whichShowsLittle
    if run.job != nil {
        return JobsLine(LookingBackWords.passedJobsCheck + strength)
    }
    return JobsLine(LookingBackWords.passedCheck) + JobsLine([.record(RecordText(verdict.check))])
        + strength
}

/// "So far": every pass labelled, then the built-in check, then the others
/// by their ids. Each check's row carries its range; the first row, which
/// adds the checks up, has none, since ranges do not add.
func auditRates(_ rates: [AuditRate]) -> [AuditRateRow] {
    let labelled = rates.reduce(0) { $0 + $1.labelled }
    guard labelled > 0 else { return [] }
    let wrong = rates.reduce(0) { $0 + $1.wrong }
    let all = AuditRateRow(
        id: "all", name: .words(LookingBackWords.allPassesChecked), about: nil,
        count: LookingBackWords.wrongOf(wrong, labelled), range: nil)
    let labelledChecks = rates.filter { $0.labelled > 0 }
    let checks =
        labelledChecks.filter { $0.check == builtInCheck }
        + labelledChecks.filter { $0.check != builtInCheck }.sorted { $0.check < $1.check }
    return [all]
        + checks.map { rate in
            let builtIn = rate.check == builtInCheck
            return AuditRateRow(
                id: "check " + rate.check,
                name: builtIn
                    ? .words(LookingBackWords.builtInCheck)
                    : .record(RecordText(rate.check, look: .mono)),
                about: builtIn ? LookingBackWords.builtInCheckShows : nil,
                count: LookingBackWords.wrongOf(rate.wrong, rate.labelled),
                range: LookingBackWords.likelyRange(
                    auditPercent(rate.lowPpm), auditPercent(rate.highPpm)))
        }
}

/// Parts per million as a percent to one decimal: 12_345 is "1.2%", and
/// 0 is "0%".
func auditPercent(_ ppm: Int) -> AppWords {
    let tenths = (ppm + 500) / 1000
    let whole = AppWords(tenths / 10)
    return tenths % 10 == 0 ? whole + "%" : whole + "." + AppWords(tenths % 10) + "%"
}
