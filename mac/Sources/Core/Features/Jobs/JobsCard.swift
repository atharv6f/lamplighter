// What a job that is about to be set up says, line by line, on the card that
// asks for the owner's yes and on the form's review: what it does, when, where
// its reply goes, its mode, its skill, what it may use, and how its check did
// on the planted answers. Its check and first-look script are drawn whole
// beside these lines, since saving the job gives it standing power.

import Foundation
import LinkRecords
import Words

/// One line of a job's card: a name, and its value.
public struct JobsCardLine: Sendable, Equatable {
    /// "Does", "When", "Replies to", ...
    public let name: AppWords
    /// What it says.
    public let value: JobsCardValue
}

/// The value of a line of a job's card.
public enum JobsCardValue: Sendable, Equatable {
    /// The app's words, perhaps with the job's own strings among them.
    case line(JobsLine)
    /// A text the service sent, drawn as it came.
    case marked(MarkedText)
}

/// The lines of a drafted job's card. `brief` is the job's words once they
/// were read whole, in place of the ones the draft came with. `accounts` are
/// the owner's accounts, so that one of several of an app is said by name.
public func jobsCardLines(
    _ draft: JobDraft, brief: MarkedText? = nil, accounts: [Connector] = [], zone: DrawingZone
) -> [JobsCardLine] {
    if let before = draft.before {
        return jobsChangeLines(draft, before: before, brief: brief, accounts: accounts, zone: zone)
    }
    let job = draft.job
    var lines = [
        JobsCardLine(name: "Does", value: .marked(brief ?? job.brief)),
        JobsCardLine(name: "When", value: .line(jobsCardWhen(job, accounts: accounts, zone: zone))),
        JobsCardLine(name: "Replies to", value: .line(jobsCardReply(job))),
        JobsCardLine(name: "Mode", value: .line(jobsCardMode(job.mode))),
    ]
    if job.repo != nil {
        lines.append(JobsCardLine(name: "Works in", value: .line(jobsCardRepo(job))))
    }
    if job.skill != nil {
        lines.append(JobsCardLine(name: "Skill", value: .line(jobsCardSkill(job))))
    }
    // One line for each account, so that what each allows is read by itself.
    lines += jobsCardAccounts(job.connectorTools, among: accounts).map {
        JobsCardLine(name: "May use", value: .line($0))
    }
    lines += jobsCardSends(job.sends, among: accounts).map {
        JobsCardLine(name: "Sends to", value: .line($0))
    }
    if let page = draft.page {
        lines.append(jobsCardPage(page))
    }
    if let addresses = job.firstLook?.addresses, !addresses.isEmpty {
        let pages = addresses.map { JobsLine([.record(RecordText($0, look: .host))]) }
        lines.append(JobsCardLine(name: "Looks first at", value: .line(jobsList(pages))))
    }
    lines.append(JobsCardLine(name: "Check", value: .line(JobsLine(jobsCardCheck(draft)))))
    return lines
}

/// The page or sheet its runs keep up to date.
func jobsCardPage(_ title: String) -> JobsCardLine {
    JobsCardLine(name: "Keeps up to date", value: .line(JobsLine([.record(RecordText(title))])))
}

/// When it runs, and how late a missed time may still run.
private func jobsCardWhen(
    _ job: Job, accounts: [Connector], zone: DrawingZone
) -> JobsLine {
    let schedule = jobsSchedule(job, accounts: accounts, ownerZone: zone)
    guard !jobsStartsOnEmail(job) else {
        // Its last sentence is about email, which is never late by itself.
        guard job.catchUpHours > 0 else { return schedule }
        let hours: AppWords = job.catchUpHours == 1 ? " hour late" : " hours late"
        return schedule + ". A run may start up to " + countWords(job.catchUpHours) + hours
    }
    switch job.catchUpHours {
    case ...0: return schedule
    case 1: return schedule + ", up to 1 hour late"
    default: return schedule + ", up to " + countWords(job.catchUpHours) + " hours late"
    }
}

/// Where its reply goes.
private func jobsCardReply(_ job: Job) -> JobsLine {
    switch job.replyPlace {
    case .mac: JobsLine("This Mac")
    case .phone: JobsLine("Your phone")
    default: JobsLine([.record(RecordText(job.replyPlace.rawValue, look: .mono))])
    }
}

/// The mode, as a chat's chip says it.
func jobsCardMode(_ mode: PermissionMode) -> JobsLine {
    switch SharedWords.permissionMode.shown(mode) {
    case .words(let words): JobsLine(words)
    case .notKnown(let text): JobsLine([.record(text)])
    }
}

/// The repository a coding job works in a copy of, and the branch it starts from.
func jobsCardRepo(_ job: Job) -> JobsLine {
    guard let repo = job.repo else { return JobsLine("No repository") }
    let named = JobsLine([.record(RecordText(repo, look: .mono))])
    guard let base = job.base else { return named }
    return named + ", from " + JobsLine([.record(RecordText(base, look: .mono))])
}

/// How far its check is: kept, being drafted, not tried yet, or what it caught. A
/// chat proposes a job with its check or with none, and none is drafted later.
func jobsCardCheck(_ draft: JobDraft) -> AppWords {
    if draft.keepsItsCheck {
        return draft.job.check == builtInCheck ? "None" : "Stays the same"
    }
    if draft.hasNoCheckOfItsOwn {
        return draft.job.repo == nil ? "None" : "Its repository's tests"
    }
    guard draft.checkText != nil else {
        return draft.fromChat == nil ? "Being drafted" : "None"
    }
    return jobsPlantedLine(draft.planted)
        ?? "Drafted with the job. Not tried on planted answers yet"
}

/// What a check's last try on planted answers found: "It caught 4 of 5
/// planted wrong answers and passed 2 of 2 right ones.", or nil before any
/// try.
func jobsPlantedLine(_ planted: [PlantedCase]) -> AppWords? {
    let wrong = planted.filter(\.wrong)
    let right = planted.filter { !$0.wrong }
    guard !planted.isEmpty else { return nil }
    var words: AppWords =
        "It caught " + countWords(wrong.filter(\.caught).count) + " of "
        + countWords(wrong.count) + " planted wrong answers"
    if !right.isEmpty {
        words =
            words + " and passed " + countWords(right.filter(\.caught).count) + " of "
            + countWords(right.count) + " right ones"
    }
    return words + "."
}

/// What a check got wrong on its planted answers: "The check failed 2 right
/// answers and missed 1 wrong answer.", or nil when it got each one right.
public func jobsCheckGotWrong(_ planted: [PlantedCase]) -> AppWords? {
    let failed = planted.filter { !$0.wrong && !$0.caught }.count
    let missed = planted.filter { $0.wrong && !$0.caught }.count
    var parts: [AppWords] = []
    if failed > 0 {
        parts.append(
            "failed " + countWords(failed) + (failed == 1 ? " right answer" : " right answers"))
    }
    if missed > 0 {
        parts.append(
            "missed " + countWords(missed) + (missed == 1 ? " wrong answer" : " wrong answers"))
    }
    guard !parts.isEmpty else { return nil }
    return "The check " + AppWords.joined(parts, separator: " and ") + "."
}
