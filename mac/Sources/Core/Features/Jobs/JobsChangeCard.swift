// What a chat's question to change a job says: each thing that changes, as it
// is now and as it would become, and of the job's words only the sentences that go
// and the ones that come.

import LinkRecords
import Words

/// The app's question for a change of a job, with the job's name in it: the one it
/// has now, since a new one stands among the lines as a change.
func jobsChangeHeading(_ draft: JobDraft) -> JobsLine {
    let name = JobsLine([.record(jobsName(draft.before ?? draft.job))])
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

/// The lines of a job's new words, and whether they say all of them. None for
/// words that stay as they are. New words that keep no sentence stand whole, since a
/// part of them could look like the old ones and hide what was added.
func jobsBriefChange(
    from old: MarkedText, to new: MarkedText
) -> (lines: [JobsCardLine], areAll: Bool) {
    guard old.text != new.text else { return ([], true) }
    if let change = jobBriefChange(from: old, to: new) {
        let gone = change.gone.map { JobsCardLine(name: "Takes out", value: .marked($0)) }
        let added = change.added.map { JobsCardLine(name: "Adds", value: .marked($0)) }
        return ([gone, added].compactMap(\.self), false)
    }
    return (
        [
            JobsCardLine(name: "Does", value: .marked(jobBriefLead(old) ?? old)),
            JobsCardLine(name: "Becomes", value: .marked(new)),
        ], true
    )
}

/// The lines of what else changes of a job. A part that would read the same as it
/// does now has none.
func jobsChangeLines(
    _ draft: JobDraft, before: Job, accounts: [Connector] = [], models: [Model] = [],
    zone: DrawingZone
) -> [JobsCardLine] {
    let after = draft.job
    func change(_ name: AppWords, _ said: (Job) -> JobsLine) -> [JobsCardLine] {
        jobsChange(name, from: [.line(said(before))], to: [.line(said(after))])
    }
    var lines = change("Name") { JobsLine([.record(jobsName($0))]) }
    lines += change("When") { jobsSchedule($0, accounts: accounts, ownerZone: zone) }
    if before.model != after.model {
        // Said also where the settings show both by one name.
        lines += [
            JobsCardLine(name: "Model", value: .line(jobsCardModel(before, among: models))),
            JobsCardLine(name: "Becomes", value: .line(jobsCardModel(after, among: models))),
        ]
    }
    lines += change("Skill", jobsCardSkill)
    lines += jobsChange(
        "May use", from: jobsUses(before.connectorTools, among: accounts),
        to: jobsUses(after.connectorTools, among: accounts))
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
    lines += change("Works in", jobsCardRepo)
    lines += change("Replies to", jobsCardReply)
    lines += change("Mode") { jobsCardMode($0.mode) }
    lines += change("Tells you", jobsCardTelling)
    lines += change("Late runs") { JobsLine(jobsCardCatchUp($0.catchUpHours)) }
    lines += change("Waits for you") { JobsLine(jobsHours($0.waitHours)) }
    lines += change("Limits") { JobsLine(jobsLimitsWords($0.limits)) }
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
    return lines + change("It is") { JobsLine($0.enabled ? "On" : "Paused") }
}

/// When it tells the owner of a run, as its form says it.
private func jobsCardTelling(_ job: Job) -> JobsLine {
    JobsLine(jobsChosen(job.telling, in: jobsTellingChoices) ?? "In a way this app does not know")
}

/// How late a missed time may still run, as its form says it.
private func jobsCardCatchUp(_ hours: Int) -> AppWords {
    jobsChosen(hours, in: jobsCatchUpChoices) ?? jobsCatchUp(hours)
}

/// The check a changed job had. New words take off the one made for the old.
private func jobsCheckBefore(_ draft: JobDraft, before: Job) -> AppWords {
    if before.repo != nil { return "Its repository's tests" }
    if before.check == builtInCheck { return "None" }
    return before.brief.text == draft.job.brief.text ? "Its old one" : "Made for the old words"
}

/// One thing that changes: what it is now under its name, then what it
/// becomes. None where both are said the same.
private func jobsChange(
    _ name: AppWords, from: [JobsCardValue], to: [JobsCardValue]
) -> [JobsCardLine] {
    guard from != to else { return [] }
    return from.map { JobsCardLine(name: name, value: $0) }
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
