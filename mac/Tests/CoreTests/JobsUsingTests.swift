// What a skill or an account says of the jobs that use it, and what a job says
// of its skill and of the chat it was set up in.

import Foundation
import LinkRecords
import TestKit
import Testing
import Words

@testable import Core

private let london = DrawingZone(ownerZone: "Europe/London", orThisMacs: "UTC")
private let now = skillsNow
private let notes = SkillName(rawValue: "release-notes")

private let releaseNotes = JobsCardValue.line(
    JobsLine([.record(RecordText("Release notes"))]))

private func jobs(_ jobs: [Job]) -> ReadState<JobListReturns> {
    .loaded(
        JobListReturns(jobs: jobs, drafts: [], problem: nil, rev: Rev(rawValue: "r"), atPos: 1))
}

private func skills(_ skills: [Skill]) -> ReadState<SkillListReturns> {
    .loaded(SkillListReturns(skills: skills, rev: Rev(rawValue: "s"), atPos: 1))
}

private func plain(_ line: JobsLine) -> String {
    line.pieces.map { piece in
        switch piece {
        case .words(let words): words.text
        case .record(let text):
            text.drawnPieces.map { piece in
                if case .shown(let characters) = piece { return characters }
                return "?"
            }.joined()
        }
    }.joined()
}

private func facts(_ job: Job, sessions: [Session] = []) -> JobFacts {
    jobFacts(
        job, sessions: Dictionary(uniqueKeysWithValues: sessions.map { ($0.id, $0) }), now: now,
        zone: london)
}

@Test func aSkillNamesTheJobsThatWorkByIt() {
    let read = jobs([
        JobsMadeUp.job("release-watch", ["skill": .string("release-notes")]),
        JobsMadeUp.job("mail-sort", ["skill": .string("mail-rules")]),
        JobsMadeUp.job("garden-water"),
        JobsMadeUp.job("weekly-news", ["skill": .string("release-notes")]),
    ])
    let users = jobsUsing(skill: notes, in: read)
    #expect(users.map(\.id.rawValue) == ["release-watch", "weekly-news"])
    #expect(users.map(\.name) == [RecordText("Release watch"), RecordText("Weekly news")])
    #expect(jobsUsing(skill: notes, in: .loading).isEmpty)
    #expect(jobsUsing(skill: notes, in: .failed(.noAnswer)).isEmpty)
}

@Test func anAccountNamesTheJobsThatMayUseItsTools() {
    let read = jobs([
        JobsMadeUp.job(
            "mail-sort",
            ["connector_tools": .array([.string("mail__search"), .string("mail__read")])]),
        JobsMadeUp.job(
            "day-plan", ["connector_tools": .array([.string("mail_two__search")])]),
        JobsMadeUp.job("garden-water"),
    ])
    #expect(jobsUsing(account: "mail", in: read).map(\.id.rawValue) == ["mail-sort"])
    #expect(jobsUsing(account: "mail_two", in: read).map(\.id.rawValue) == ["day-plan"])
}

@Test func theQuestionBeforeARemovalNamesTheJobsThatWontRun() {
    func said(_ ids: String...) -> String? {
        jobsStopWithout(account: "mail", in: jobs(ids.map(mailJob))).map(plain)
    }
    #expect(said() == nil)
    #expect(said("mail-sort") == "The job Mail sort uses it and won't run without it.")
    #expect(
        said("mail-sort", "day-plan")
            == "The jobs Mail sort and Day plan use it and won't run without it.")
    #expect(
        said("mail-sort", "day-plan", "weekly-news", "bills", "trips")
            == "The jobs Mail sort, Day plan, Weekly news and 2 more use it and won't run without it."
    )
}

@Test func theQuestionBeforeASkillGoesNamesItsJobsAndSaysWhenItCantKnow() {
    let read = jobs([JobsMadeUp.job("weekly-news", ["skill": .string("release-notes")])])
    #expect(
        jobsStopWithout(skill: notes, in: read).map(plain)
            == "The job Weekly news uses it and won't run without it.")
    #expect(jobsStopWithout(skill: SkillName(rawValue: "mail-rules"), in: read) == nil)
    #expect(
        jobsStopWithout(skill: notes, in: .failed(.noAnswer)).map(plain)
            == couldNotRead)
    // A jobs file that never loaded gives no jobs and why, not "none".
    let broken = JobListReturns(
        jobs: [], drafts: [], problem: modelText("Line 3 is wrong."), rev: Rev(rawValue: "r"),
        atPos: 1)
    #expect(jobsStopWithout(skill: notes, in: .loaded(broken)).map(plain) == couldNotRead)
}

private let couldNotRead = "Your jobs couldn't be read, so check that none of them uses it."

@Test func theQuestionSaysThatItIsStillChecking() {
    #expect(jobsStopWithout(skill: notes, in: .loading).map(plain) == "Checking which jobs use it.")
    #expect(
        jobsStopWithout(account: "mail", in: .notAsked).map(plain) == "Checking which jobs use it.")
}

private func mailJob(_ id: String) -> Job {
    JobsMadeUp.job(id, ["connector_tools": .array([.string("mail__search")])])
}

@Test func aJobsPageNamesItsSkillAndOpensIt() {
    let skill = facts(JobsMadeUp.job("weekly-news", ["skill": .string("release-notes")])).skill
    #expect(skill?.name == RecordText("Release notes"))
    #expect(skill?.opens == .skill(notes))
    #expect(facts(JobsMadeUp.job("weekly-news")).skill == nil)
}

@Test func aJobsPageNamesTheChatItWasSetUpInWhileThatChatIsThere() {
    let job = JobsMadeUp.job("weekly-news", ["from_chat": .string("ses_news")])
    let chat = MadeUp.session("ses_news", with: ["name": .string("News each week")])
    let setUpIn = facts(job, sessions: [chat]).setUpIn
    #expect(setUpIn?.name == .named(RecordText("News each week")))
    #expect(setUpIn?.opens == .chat(SessionId(rawValue: "ses_news")))
    // Deleted since, so the name would open nothing.
    #expect(facts(job).setUpIn == nil)
    #expect(facts(JobsMadeUp.job("weekly-news"), sessions: [chat]).setUpIn == nil)
}

@Test func aNewJobsCardNamesItsSkill() {
    func skillLines(_ fields: [String: Json]) -> [JobsCardLine] {
        let draft = JobsMadeUp.draft(
            "draft_1", job: "weekly-news", checkDrafted: true, jobFields: fields)
        return jobsCardLines(draft, zone: london).filter { $0.name == "Skill" }
    }
    #expect(
        skillLines(["skill": .string("release-notes")]) == [
            JobsCardLine(name: "Skill", value: releaseNotes)
        ])
    #expect(skillLines([:]).isEmpty)
}

@Test func aChangedSkillShowsTheOldOneAndTheNewOne() {
    let before = JobsMadeUp.job("weekly-news", ["skill": .string("release-notes")])
    let draft = JobsMadeUp.draft(
        "draft_1", job: "weekly-news", checkDrafted: false, replaces: "made-up-hash",
        changed: ["skill"])
    #expect(
        jobsChangeLines(draft, before: before, brief: nil, zone: london) == [
            JobsCardLine(name: "Skill", value: releaseNotes),
            JobsCardLine(name: "Becomes", value: .line(JobsLine("None"))),
        ])
}

@Test func theFormOffersTheSkillsInUseAndNone() {
    let read = skills([
        madeUpSkill("release-notes"), madeUpSkill("mail-rules", state: .suggested),
        madeUpSkill("trip-plans"), madeUpSkill("tax-notes", on: false),
    ])
    let choices = jobsSkillChoices(read, holding: "trip-plans")
    #expect(choices.map(\.id) == ["", "release-notes", "trip-plans"])
    #expect(choices.map { plain($0.words) } == ["None", "Release notes", "Trip plans"])
    #expect(jobsSkillChoices(skills([]), holding: "").isEmpty)
    #expect(jobsSkillChoices(.loading, holding: "").isEmpty)
}

@Test func aSkillTheJobHoldsThatIsNotInUseIsStillShown() {
    let choices = jobsSkillChoices(skills([madeUpSkill("release-notes")]), holding: "old-rules")
    #expect(choices.map(\.id) == ["", "release-notes", "old-rules"])
    #expect(choices.last.map { plain($0.words) } == "Old rules, not in use")
}

@Test func theFormSendsTheSkillPickedAndAnEmptyTextForNone() throws {
    let job = JobsMadeUp.job("weekly-news", ["skill": .string("release-notes")])
    var values = try #require(JobsFormValues(job))
    #expect(values.form(draftCheck: nil).skill == "release-notes")
    // Left out would keep the old one, so taking it away is said.
    values.skill = ""
    #expect(values.form(draftCheck: nil).skill == "")
    let none = try #require(JobsFormValues(JobsMadeUp.job("weekly-news")))
    #expect(none.form(draftCheck: nil).skill == "")
}
