// The jobs page's picture is drawn from its fixture's reads: the list, and
// today's occurrences that say how each job stands.

import Core
import Foundation
import LinkRecords
import TestKit
import Testing

private func screenFixture(_ name: String) throws -> Fixture {
    let file = URL(fileURLWithPath: #filePath)
        .deletingLastPathComponent()  // FixtureTests
        .deletingLastPathComponent()  // Tests
        .deletingLastPathComponent()
        .appendingPathComponent("Fixtures/screens/\(name).json")
    return try JSONDecoder().decode(Fixture.self, from: Data(contentsOf: file))
}

@MainActor @Test func theJobsPictureListsEachJobWithHowItStandsToday() throws {
    let frame = try screenFixture("Jobs").pictureFrame()
    let loader = frame.source.loader
    let today = JobRunsParams(from: Time(jobsStartOfDay(frame.now(), in: frame.zone)))
    let state = jobsState(
        list: loader.state(Calls.jobList, JobListParams()),
        today: loader.list(Calls.jobRuns, today),
        store: frame.source.store, now: frame.now(), zone: frame.zone)
    guard case .loaded(let jobs, let drafts) = state.list else {
        Issue.record("The list is \(state.list)")
        return
    }
    let shown = jobs.map { "\($0.job.rawValue): \($0.outcome?.words.text ?? "-")" }
    #expect(
        shown == [
            "flat-rota: Needs you", "bills-reminder: Failed today",
            "inbox-digest: Running, step 3", "release-watch: Verified today",
            "morning-notes: Verified today", "tidy-downloads: Done today, late",
        ])
    #expect(
        jobs.map { line($0.detail) } == [
            "Wednesdays at 09:00. Next: Wednesday 16 Dec, 09:00",
            "Mondays and Wednesdays at 09:00. Next: Monday 09:00",
            "Every day at 14:15. Next: tomorrow 14:15",
            "Every 2 hours, when a page has changed. Next: 15:00",
            "Weekdays at 07:30. Next: tomorrow 07:30",
            "Every day at 02:00. Private. Next: tomorrow 02:00",
        ])
    #expect(drafts.isEmpty)
    #expect(state.problem == nil)
}

@MainActor @Test func theJobPictureShowsItsRunsWithTheSkippedTimesFolded() throws {
    let frame = try screenFixture("Job").pictureFrame()
    let loader = frame.source.loader
    let job = JobId(rawValue: "release-watch")
    let state = jobState(
        job: loader.state(Calls.jobGet, JobGetParams(job: job)),
        runs: loader.list(Calls.jobRuns, JobRunsParams(job: job)), now: frame.now(),
        zone: frame.zone)
    guard case .loaded(let facts, .loaded(let rows, let more)) = state else {
        Issue.record("The page is \(state)")
        return
    }
    #expect(line(facts.when) == "Every 2 hours, when a page has changed. Next: 15:00")
    #expect(line(facts.mode) == "Auto mode")
    #expect(rows.map(\.when.text) == ["Today 09:00", "Today", "Tue 21:00", "Mon 15:00"])
    #expect(
        rows.map { $0.outcome?.words.text ?? "-" } == [
            "Verified", "-", "Could not be checked", "Verified, after 1 repair",
        ])
    #expect(more == .end)
}

/// The line as one string, its record pieces as they are shown.
private func line(_ line: JobsLine) -> String {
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

@MainActor @Test func theReviewPictureOpensTheDraftLeftEarlier() throws {
    let frame = try screenFixture("JobFormReview").pictureFrame()
    guard case .loaded(let list) = frame.source.loader.state(Calls.jobList, JobListParams()),
        let draft = list.drafts.first
    else {
        Issue.record("The jobs' read has no draft")
        return
    }
    let flow = JobsFormFlow(store: frame.source.store, acts: nil, navigation: frame.navigation)
    flow.reopen(draft)
    guard case .drafted(let lines) = flow.reviewCard(zone: frame.zone) else {
        Issue.record("The review draws no card")
        return
    }
    #expect(lines.map(\.name.text) == ["Does", "When", "Replies to", "Mode", "Check"])
    #expect(
        lines.last?.value
            == .line(
                JobsLine(
                    "It caught 5 of 5 planted wrong answers and passed 2 of 2 right ones.")))
}

@MainActor @Test func theFailedRunPictureShowsEachTryAndTheReplyMarkedAsFailed() throws {
    let frame = try screenFixture("JobFailed").pictureFrame()
    let loader = frame.source.loader
    let job = JobId(rawValue: "bills-reminder")
    guard case .loaded(let list) = loader.list(Calls.jobRuns, JobRunsParams(job: job)),
        let failed = jobLastFailed(list.pages.flatMap(\.occurrences)),
        let session = failed.session,
        case .loaded(let timeline) = loader.state(
            Calls.sessionTimeline, SessionTimelineParams(session: session))
    else {
        Issue.record("The picture has no failed run with its timeline")
        return
    }
    #expect(frame.source.store.facts?.offers("sessions") == true)
    let facts = jobFailedFacts(
        failed, items: timeline.items, runs: timeline.runs, now: frame.now(), zone: frame.zone)
    #expect(facts.heading == "What it tried, today at 09:00")
    #expect(facts.tries.map(\.who.text) == ["First try", "Repair 1, moved up a model", "Repair 2"])
    #expect(facts.cost == "$0.06")
    #expect(facts.reply?.source == .model)
    #expect(facts.notice.text.hasPrefix("Today's run failed after 2 repairs."))
}

@MainActor @Test func theCheckPictureSaysWhatItCaughtAndWhatAPassIsWorth() throws {
    let frame = try screenFixture("JobCheck").pictureFrame()
    let loader = frame.source.loader
    let job = JobId(rawValue: "bills-reminder")
    guard case .loaded(let read) = loader.state(Calls.jobGet, JobGetParams(job: job)),
        case .loaded(let answer) = loader.state(
            Calls.checkGet, CheckGetParams(check: read.job.check))
    else {
        Issue.record("The picture has no check")
        return
    }
    let facts = jobCheckFacts(answer.check, job: job)
    #expect(facts.wrongNote == "4 of 5 caught")
    #expect(facts.rightNote == "2 of 2 passed")
    #expect(facts.wrong.last?.outcome == JobsOutcome(.fail, "Missed"))
    #expect(facts.lead.text.hasPrefix("It caught 4 of 5 planted wrong answers"))
}

@MainActor @Test func theEditPictureFillsTheFormInFromTheJob() throws {
    let frame = try screenFixture("JobEdit").pictureFrame()
    let job = JobId(rawValue: "release-watch")
    guard case .loaded(let answer) = frame.source.loader.state(Calls.jobGet, JobGetParams(job: job))
    else {
        Issue.record("The picture has no job")
        return
    }
    let flow = JobsFormFlow(store: frame.source.store, acts: nil, navigation: frame.navigation)
    flow.startEditing(answer.job)
    #expect(flow.values.job == job)
    #expect(flow.values.schedule == .every(minutes: 120))
    #expect(flow.values.firstLookAddresses?.count == 3)
    #expect(flow.values.mode == .auto)
    #expect(!flow.cannotEdit)
    #expect(frame.source.store.facts?.offers("job_edit") == true)
}

@MainActor @Test func theRehearsalPictureFollowsTheRehearsalItsWindowNames() throws {
    let fixture = try screenFixture("JobRehearse")
    let frame = fixture.pictureFrame()
    guard case .string(let id) = fixture.local["jobs.rehearsal"] else {
        Issue.record("The picture names no rehearsal")
        return
    }
    let rehearsing = JobRehearsing(
        job: JobId(rawValue: "tidy-downloads"), store: frame.source.store, acts: nil)
    rehearsing.follow(OperationId(rawValue: id))
    guard case .rehearsed(let rehearsal) = rehearsing.stage else {
        Issue.record("The rehearsal is \(rehearsing.stage)")
        return
    }
    let facts = jobRehearsalFacts(rehearsal)
    #expect(facts.used == "Used 9 steps and 48 seconds, and no money")
    #expect(facts.refused == "It would have made 1 change or outward action, and it was refused.")
}

@MainActor @Test func theLimitsPictureSetsEachLimitBesideTheMostARunUsed() throws {
    let fixture = try screenFixture("JobUse")
    #expect(fixture.local["jobs.edit_part"] == .string("limits"))
    let frame = fixture.pictureFrame()
    let read = JobUseParams(job: JobId(rawValue: "release-watch"))
    guard case .loaded(let use) = frame.source.loader.state(Calls.jobUse, read) else {
        Issue.record("The picture has no record of use")
        return
    }
    let facts = jobUseFacts(use)
    #expect(facts.steps == "Its largest run used 9")
    #expect(facts.fitted == JobLimits(steps: 15, seconds: 120, cost: 50_000))
    #expect(try screenFixture("JobMore").local["jobs.edit_part"] == .string("more"))
}

@MainActor @Test func theLivePictureFollowsTheRunAgainstItsLimits() throws {
    let frame = try screenFixture("JobLive").pictureFrame()
    let loader = frame.source.loader
    let job = JobId(rawValue: "inbox-digest")
    guard let working = frame.source.store.status?.working.first(where: { $0.job?.job == job }),
        case .loaded(let read) = loader.state(Calls.jobGet, JobGetParams(job: job)),
        case .loaded(let timeline) = loader.state(
            Calls.sessionTimeline, SessionTimelineParams(session: working.session))
    else {
        Issue.record("The picture has no run at work with its timeline")
        return
    }
    let facts = jobLiveFacts(
        working, job: read.job, items: timeline.items, runs: timeline.runs, now: frame.now(),
        zone: frame.zone)
    #expect(facts.since == "Running now, since 14:15")
    #expect(
        facts.steps.map { line($0.line) } == [
            "Searched work/mail: 12 files", "Read work/mail/new-since-yesterday.mbox",
            "Writing work/inbox-digest.md", "Then its check",
        ])
    #expect(facts.used == "Step 3 of 10. 1 minute of its 5. No money spent.")
}

@MainActor @Test func theModelDownPictureSaysThePrivateJobWaits() throws {
    let frame = try screenFixture("ModelDown").pictureFrame()
    let loader = frame.source.loader
    #expect(loader.modelDown?.onlyModel == false)
    guard case .loaded(let answer) = loader.state(Calls.jobList, JobListParams()),
        let words = jobsPrivateWaiting(answer.jobs, now: frame.now(), zone: frame.zone)
    else {
        Issue.record("The picture has no private job waiting")
        return
    }
    // The picture sets no owner zone, so the time says it is UTC.
    #expect(
        line(words)
            == "tidy-downloads is a private job. Its next run, tomorrow 02:00 UTC, will not start"
            + " unless the model on this Mac is back by then.")
}

@MainActor @Test func theNewJobPictureIsAChatWhoseProposalWaitsWithItsFormOpen() throws {
    let frame = try screenFixture("JobNew").pictureFrame()
    let open = frame.source.store.openQuestions
    #expect(chatProposesAJob(SessionId(rawValue: "ses_made_up_6"), open: open))
    #expect(!chatProposesAJob(SessionId(rawValue: "ses_made_up_2"), open: open))
    // The links and "Fill in a form instead" are drawn only where the form
    // opens, and the chat plugs in the jobs' parts.
    let offered = Set(frame.source.store.facts?.hello.capabilities ?? [])
    #expect(gate(.jobForm, lines: areaLines, offered: offered, built: [.jobForm]) != .needsNewer)
    guard case .opens(let parts) = gate(.chat, lines: areaLines, offered: offered, built: [.chat])
    else {
        Issue.record("The chat does not open")
        return
    }
    #expect(parts.contains(JobsRoutes.draftLinksPart))
    #expect(parts.contains(JobsRoutes.formInsteadPart))
}
