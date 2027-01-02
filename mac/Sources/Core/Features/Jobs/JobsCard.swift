// What a job that is about to be set up says, on the card that asks for the
// owner's yes and on the form's review: what it does in a sentence, when, what it
// may use and where it sends. Its reply's place, its mode, its model, its skill and
// its check are said where they are not the usual ones. All of its words, its check
// and its first-look script stand behind a press, and are read whole before the yes,
// since saving the job gives it standing power.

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

/// A job's card: what the job does in a sentence, the lines that matter, and all
/// the rest behind a press.
public struct JobsCard: Sendable, Equatable {
    /// What the job does, over its lines. Nil on a change whose lines say it.
    public let lead: MarkedText?
    /// Its lines. What is as usual, such as a reply on this Mac, has none.
    public let lines: [JobsCardLine]
    /// The job's words whole, where the card shows only a part of them.
    public let brief: MarkedText?
    /// Its check, a script.
    public let check: MarkedText?
    /// Its first-look script.
    public let firstLook: MarkedText?

    /// Whether anything stands behind the press.
    public var hasMore: Bool { brief != nil || check != nil || firstLook != nil }
}

/// The card of a drafted job. `text` gives each of its texts, read whole once that
/// was needed. `accounts` are the owner's accounts, so that one of several of an app
/// is said by name, and `models` those of the settings.
public func jobsCard(
    _ draft: JobDraft, text: (JobsCardText) -> MarkedText?, accounts: [Connector] = [],
    models: [Model] = [], zone: DrawingZone
) -> JobsCard {
    let brief = text(.brief) ?? draft.job.brief
    let (check, firstLook) = (text(.check), text(.firstLook))
    guard let before = draft.before else {
        let lead = jobBriefLead(brief)
        return JobsCard(
            lead: lead ?? brief,
            lines: jobsCardLines(draft, accounts: accounts, models: models, zone: zone),
            brief: lead == nil ? nil : brief, check: check, firstLook: firstLook)
    }
    if draft.changed == ["enabled"] {
        let lead = jobBriefLead(brief)
        let when = jobsSchedule(draft.job, accounts: accounts, ownerZone: zone)
        return JobsCard(
            lead: lead ?? brief, lines: [JobsCardLine(name: "When", value: .line(when))],
            brief: lead == nil ? nil : brief, check: check, firstLook: firstLook)
    }
    let words = jobsBriefChange(from: text(.briefBefore) ?? before.brief, to: brief)
    return JobsCard(
        lead: nil,
        lines: words.lines
            + jobsChangeLines(
                draft, before: before, accounts: accounts, models: models, zone: zone),
        brief: words.areAll ? nil : brief, check: check, firstLook: firstLook)
}

/// The lines of a drafted job's card.
func jobsCardLines(
    _ draft: JobDraft, accounts: [Connector] = [], models: [Model] = [], zone: DrawingZone
) -> [JobsCardLine] {
    let job = draft.job
    var lines = [
        JobsCardLine(name: "When", value: .line(jobsCardWhen(job, accounts: accounts, zone: zone)))
    ]
    if let words = job.until?.words {
        lines.append(
            JobsCardLine(name: "Until", value: .line(JobsLine([.record(RecordText(words))]))))
    }
    if job.repo != nil {
        lines.append(JobsCardLine(name: "Works in", value: .line(jobsCardRepo(job))))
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
    return lines + jobsCardUnusual(draft, models: models)
}

/// The lines of what most jobs have the same, each only where this one differs.
private func jobsCardUnusual(_ draft: JobDraft, models: [Model]) -> [JobsCardLine] {
    let job = draft.job
    var lines: [JobsCardLine] = []
    if job.skill != nil {
        lines.append(JobsCardLine(name: "Skill", value: .line(jobsCardSkill(job))))
    }
    if job.model != nil {
        lines.append(JobsCardLine(name: "Model", value: .line(jobsCardModel(job, among: models))))
    }
    if job.replyPlace != .mac {
        lines.append(JobsCardLine(name: "Replies to", value: .line(jobsCardReply(job))))
    }
    if job.mode != .auto {
        lines.append(JobsCardLine(name: "Mode", value: .line(jobsCardMode(job.mode))))
    }
    let check = jobsCardCheck(draft)
    if check != noCheck {
        lines.append(JobsCardLine(name: "Check", value: .line(JobsLine(check))))
    }
    return lines
}

/// The page or sheet its runs keep up to date.
func jobsCardPage(_ title: String) -> JobsCardLine {
    JobsCardLine(name: "Keeps up to date", value: .line(JobsLine([.record(RecordText(title))])))
}

/// The model a job's runs use, by the name the settings show.
func jobsCardModel(_ job: Job, among models: [Model]) -> JobsLine {
    guard let own = job.model else {
        // One kept here goes on here, whatever the main model is.
        return JobsLine(job.keptHere ? "A model on this Mac" : "The main model")
    }
    let known = models.first { $0.name == own }
    return JobsLine([.record(known.map(modelShown) ?? RecordText(own))])
}

/// What the card says of a job whose runs no script checks.
private let noCheck: AppWords = "None"

/// How late a missed time may still run, in hours, when nothing was said of it.
private let usualCatchUp = 12

/// When it runs, and how late a missed time may still run where that is unusual.
private func jobsCardWhen(
    _ job: Job, accounts: [Connector], zone: DrawingZone
) -> JobsLine {
    let schedule = jobsSchedule(job, accounts: accounts, ownerZone: zone)
    guard !jobsStartsOnEmail(job) else {
        // Its last sentence is about email, which is never late by itself.
        guard job.catchUpHours > 0, job.catchUpHours != usualCatchUp else { return schedule }
        let hours: AppWords = job.catchUpHours == 1 ? " hour late" : " hours late"
        return schedule + ". A run may start up to " + countWords(job.catchUpHours) + hours
    }
    switch job.catchUpHours {
    case ...0, usualCatchUp: return schedule
    case 1: return schedule + ", up to 1 hour late"
    default: return schedule + ", up to " + countWords(job.catchUpHours) + " hours late"
    }
}

/// Where its reply goes.
func jobsCardReply(_ job: Job) -> JobsLine {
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
        return draft.job.check == builtInCheck ? noCheck : "Stays the same"
    }
    if draft.hasNoCheckOfItsOwn {
        return draft.job.repo == nil ? noCheck : "Its repository's tests"
    }
    guard draft.checkText != nil else {
        return draft.fromChat == nil ? "Being drafted" : noCheck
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
