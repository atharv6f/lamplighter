// What a chat's question to change a job says: each thing that changes, as it
// is now and as it would become. A question that only pauses a job or turns
// it back on changes none of its lines, so it says what the job does and when.

import LinkRecords
import Words

/// The app's question for a change of a job, with the job's name in it.
func jobsChangeHeading(_ draft: JobDraft) -> JobsLine {
    let name = JobsLine([.record(RecordText(draft.job.id.rawValue))])
    guard draft.changed == ["enabled"] else {
        return JobsLine("Change the job ") + name + "?"
    }
    return draft.job.enabled
        ? JobsLine("Turn the job ") + name + " back on?"
        : JobsLine("Pause the job ") + name + "?"
}

/// The word on the button that says yes to a change of a job.
func jobsChangeYes(_ draft: JobDraft) -> AppWords {
    guard draft.changed == ["enabled"] else { return "Change" }
    return draft.job.enabled ? "Turn on" : "Pause"
}

/// The lines of a changed job's card.
func jobsChangeLines(
    _ draft: JobDraft, before: Job, brief: MarkedText?, accounts: [Connector] = [],
    zone: DrawingZone
) -> [JobsCardLine] {
    let after = draft.job
    let does = JobsCardValue.marked(brief ?? after.brief)
    let when = JobsCardValue.line(jobsSchedule(after, accounts: accounts, ownerZone: zone))
    guard draft.changed != ["enabled"] else {
        return [JobsCardLine(name: "Does", value: does), JobsCardLine(name: "When", value: when)]
    }
    var lines: [JobsCardLine] = []
    if before.brief.text != after.brief.text {
        lines += jobsChange("Does", from: [.marked(before.brief)], to: [does])
    }
    let whenBefore = JobsCardValue.line(jobsSchedule(before, accounts: accounts, ownerZone: zone))
    if whenBefore != when {
        lines += jobsChange("When", from: [whenBefore], to: [when])
    }
    if before.skill != after.skill {
        lines += jobsChange(
            "Skill", from: [.line(jobsCardSkill(before))], to: [.line(jobsCardSkill(after))])
    }
    if before.connectorTools != after.connectorTools {
        lines += jobsChange(
            "May use", from: jobsUses(before.connectorTools, among: accounts),
            to: jobsUses(after.connectorTools, among: accounts))
    }
    if before.sends != after.sends {
        lines += jobsChange(
            "Sends to", from: jobsSendsTo(before.sends, among: accounts),
            to: jobsSendsTo(after.sends, among: accounts))
    } else {
        // What else changes may change what those people are told.
        lines += jobsCardSends(after.sends, among: accounts).map {
            JobsCardLine(name: "Sends to", value: .line($0))
        }
    }
    if before.repo != after.repo || before.base != after.base {
        lines += jobsChange(
            "Works in", from: [.line(jobsCardRepo(before))], to: [.line(jobsCardRepo(after))])
    }
    if before.check != after.check {
        lines += jobsChange(
            "Check", from: [.line(JobsLine(jobsCheckBefore(draft, before: before)))],
            to: [.line(JobsLine(jobsCardCheck(draft)))])
    }
    if let page = draft.page {
        lines.append(jobsCardPage(page))
    } else if before.keeps != nil, after.keeps == nil {
        lines.append(JobsCardLine(name: "Keeps up to date", value: .line(JobsLine("Nothing"))))
    }
    if before.enabled != after.enabled {
        lines += jobsChange("It is", from: [jobsIsOn(before)], to: [jobsIsOn(after)])
    }
    return lines
}

/// The check a changed job had. New words take off the one made for the old.
private func jobsCheckBefore(_ draft: JobDraft, before: Job) -> AppWords {
    if before.repo != nil { return "Its repository's tests" }
    if before.check == builtInCheck { return "None" }
    return before.brief.text == draft.job.brief.text ? "Its old one" : "Made for the old words"
}

/// One thing that changes: what it is now under its name, then what it
/// becomes.
private func jobsChange(
    _ name: AppWords, from: [JobsCardValue], to: [JobsCardValue]
) -> [JobsCardLine] {
    from.map { JobsCardLine(name: name, value: $0) }
        + to.map { JobsCardLine(name: "Becomes", value: $0) }
}

/// One line for each account a job may use, or that it may use none.
private func jobsUses(_ tools: [String], among accounts: [Connector]) -> [JobsCardValue] {
    let accounts = jobsCardAccounts(tools, among: accounts).map { JobsCardValue.line($0) }
    return accounts.isEmpty ? [.line(JobsLine("No account"))] : accounts
}

/// One line for each place a job sends to by itself, or that there is none.
private func jobsSendsTo(_ sends: [JobSend]?, among accounts: [Connector]) -> [JobsCardValue] {
    let places = jobsCardSends(sends, among: accounts).map { JobsCardValue.line($0) }
    return places.isEmpty ? [.line(JobsLine("Nowhere without asking"))] : places
}

private func jobsIsOn(_ job: Job) -> JobsCardValue {
    .line(JobsLine(job.enabled ? "On" : "Paused"))
}
