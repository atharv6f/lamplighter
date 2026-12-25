// The jobs page's picture is drawn from its fixture's reads: the list, and
// today's occurrences that its timeline shows.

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

@MainActor @Test func theJobsPictureShowsTodayThenWhatIsToCome() throws {
    let frame = try screenFixture("Jobs").pictureFrame()
    let loader = frame.source.loader
    let today = JobRunsParams(from: Time(jobsStartOfDay(frame.now(), in: frame.zone)))
    let state = jobsListState(
        list: loader.state(Calls.jobList, JobListParams()),
        today: loader.list(Calls.jobRuns, today),
        left: [], store: frame.source.store, now: frame.now(), zone: frame.zone)
    guard case .loaded(let days, let resting, let drafts) = state else {
        Issue.record("The list is \(state)")
        return
    }
    #expect(days.map(\.title.text) == ["Today", "Tomorrow", "Monday, Dec 14", "Wednesday, Dec 16"])
    #expect(
        days[0].rows.map(said) == [
            "2:00 AM done tidy-downloads: 31 files moved, none deleted",
            "7:30 AM done morning-notes: Two meetings and one bill today",
            "8:00 AM needsYou morning-mail: Couldn't finish. No Gmail account is connected, so there "
                + "was no mail to read",
            "9:00 AM needsYou flat-rota: asks",
            "9:00 AM needsYou bills-reminder: Failed. The reminder names $420.00, for the wrong "
                + "invoice.",
            "9:00 AM done release-watch: Larkspur 4.2 is out, with a sign-in fix",
            "1:00 PM done release-watch: Nothing new",
            "2:15 PM working inbox-digest: Running, step 3", "2:16 PM now",
            "3:00 PM coming release-watch: Look at the three Larkspur release pages. If one "
                + "changed, say which release is new and what changed in it.",
        ])
    #expect(
        days[1].rows.map(said) == [
            "2:00 AM again: Tidy downloads, Morning notes, Morning mail and Inbox digest, at the "
                + "same times as today"
        ])
    #expect(resting.isEmpty && drafts.isEmpty)
}

@MainActor @Test(.timeLimit(.minutes(1))) func theTrialAppShowsTheWeekOfItsFixture() async throws {
    let fixture = try screenFixture("Jobs.week")
    let shell = TrialShell(fixture: fixture, clock: HandClock(startingAt: fixture.now.date))
    #expect(shell.switches.value(of: .jobsAsWeek))
    // Its other reads are not waited for: the fixture leaves some unanswered.
    Task { await shell.open(socket: "/made-up/fixture.sock") }
    while shell.source.store.facts == nil, !Task.isCancelled {
        await Task.yield()
    }
    let frame = shell.frame
    let loader = shell.source.loader
    let week = jobsWeekParams(now: frame.now(), zone: frame.zone)
    await loader.openList(Calls.jobRuns, week)
    guard case .loaded = loader.list(Calls.jobRuns, week) else {
        Issue.record("The week's read is \(loader.list(Calls.jobRuns, week))")
        return
    }
}

@MainActor @Test func theWeeksPictureShowsEachJobsDaysWithTheOneThatCouldNotFinish() throws {
    let frame = try screenFixture("Jobs.week").pictureFrame()
    #expect(frame.services.switches.value(of: .jobsAsWeek))
    let loader = frame.source.loader
    let state = jobsWeekState(
        list: loader.state(Calls.jobList, JobListParams()),
        week: loader.list(Calls.jobRuns, jobsWeekParams(now: frame.now(), zone: frame.zone)),
        now: frame.now(), zone: frame.zone)
    guard case .loaded(let week) = state else {
        Issue.record("The week is \(state)")
        return
    }
    let rows = week.rows.map { row in
        "\(row.job.rawValue): "
            + row.cells.map { $0.map { String($0.words.text.prefix(1)) } ?? "-" }.joined()
    }
    #expect(
        rows == [
            "flat-rota: --N----", "bills-reminder: D-N----", "inbox-digest: DDRCCCC",
            "release-watch: DDDCCCC", "morning-notes: DDDCC--", "tidy-downloads: DDDCCCC",
            "morning-mail: -DNCCCC",
        ])
}

/// A row of the timeline in one string: its time, its dot, its job, its line.
private func said(_ row: JobsTimelineRow) -> String {
    switch row {
    case .now(let time): return "\(time.text) now"
    case .again(let at, let names): return "\(at.text) again: \(line(names))"
    case .run(let run):
        let found =
            switch run.said {
            case .line(let words): line(words)
            case .question: "asks"
            }
        return "\(run.at.text) \(run.dot) \(run.job.rawValue): \(found)"
    }
}

@MainActor @Test func theJobPictureShowsItsNewestResultWithItsReply() throws {
    let frame = try screenFixture("Job").pictureFrame()
    let loader = frame.source.loader
    let job = JobId(rawValue: "release-watch")
    let state = jobState(
        job: loader.state(Calls.jobGet, JobGetParams(job: job)),
        runs: loader.list(Calls.jobRuns, JobRunsParams(job: job)),
        sessions: frame.source.store.sessions, now: frame.now(), zone: frame.zone)
    guard case .loaded(let facts, .loaded(let results, let quietSince, let more)) = state else {
        Issue.record("The page is \(state)")
        return
    }
    #expect(facts.name == RecordText("Release watch"))
    #expect(line(facts.when) == "Every 2 hours, when a page has changed. Next: 3:00 PM")
    #expect(line(facts.mode) == "Auto mode")
    #expect(quietSince == "Looked 2 times and found nothing new, so no run started.")
    #expect(
        results.map { "\($0.when.text) | \(line($0.line)) | \($0.outcome?.words.text ?? "-")" } == [
            "Today 9:00 AM | Larkspur 4.2 is out, with a sign-in fix | Verified",
            "Tue 9:00 PM | Couldn't finish. The changelog page did not answer | Couldn't finish",
            "Mon 3:00 PM | Larkspur 4.1.3 is out | Verified, after 1 repair",
        ])
    #expect(more == .end)
    guard case .reply(let place, _) = results[0].shows,
        case .loaded(let chat) = loader.state(
            Calls.sessionTimeline, SessionTimelineParams(session: place.session))
    else {
        Issue.record("The newest result has no chat to read")
        return
    }
    #expect(jobReply(chat.items, run: place.run)?.text.hasPrefix("## What changed") == true)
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
        let failed = list.pages.flatMap(\.occurrences).first(where: { $0.state == .failed }),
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
    #expect(facts.heading == "What it tried, today at 9:00 AM")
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
    #expect(facts.since == "Running now, since 2:15 PM")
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
            == "tidy-downloads is a private job. Its next run, tomorrow 2:00 AM, will not start"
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
