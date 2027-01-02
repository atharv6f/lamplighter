// The jobs' pictures are drawn from their fixtures' reads.

import Core
import Foundation
import LinkRecords
import TestKit
import Testing

func screenFixture(_ name: String) throws -> Fixture {
    let file = URL(fileURLWithPath: #filePath)
        .deletingLastPathComponent()  // FixtureTests
        .deletingLastPathComponent()  // Tests
        .deletingLastPathComponent()
        .appendingPathComponent("Fixtures/screens/\(name).json")
    return try JSONDecoder().decode(Fixture.self, from: Data(contentsOf: file))
}

@MainActor @Test func theJobsPictureShowsWhatNeedsYouThenWhatIsNewThenTheRest() throws {
    let frame = try screenFixture("Jobs").pictureFrame()
    let loader = frame.source.loader
    let state = jobsListState(
        list: loader.state(Calls.jobList, JobListParams()),
        newest: loader.state(Calls.jobNewest, JobNewestParams()),
        left: [], store: frame.source.store, now: frame.now(), zone: frame.zone)
    guard case .loaded(let page) = state else {
        Issue.record("The list is \(state)")
        return
    }
    #expect(
        page.cards.map(said) == [
            "[Needs you] Bills reminder: One invoice is due on Friday | The last run failed",
            "[Needs you] Morning mail: The last run couldn't finish"
                + " | No Gmail account is connected, so there was no mail to read",
            "[Needs you] Flat rota: Rowan has the kitchen this week"
                + " | Next: Wednesday, Dec 16, 9:00 AM",
            "[New] Release watch: Larkspur 4.2 is out | It fixes the sign-in loop.",
            "Morning notes: Two meetings and one bill today | The bill is due on Friday.",
            "Tidy downloads: 31 files moved | None deleted.",
            "Inbox digest: Three need an answer | Running now",
        ])
    #expect(page.finished.map(said) == ["Concert tickets: Tickets are on sale | They cost $45."])
    #expect(page.drafts.isEmpty)
}

/// A card in one string: its mark, its name, its headline and its line.
private func said(_ card: JobsTile) -> String {
    let mark = card.mark.map { "[\($0.words.text)] " } ?? ""
    let below = card.line.map { " | " + line($0) } ?? ""
    return mark + line(JobsLine([.record(card.name)])) + ": " + line(card.headline) + below
}

@MainActor @Test func theJobPictureOpensWithWhereItStandsAndShowsItsNewestReply() throws {
    let frame = try screenFixture("Job").pictureFrame()
    let loader = frame.source.loader
    let job = JobId(rawValue: "release-watch")
    let state = jobState(
        job: loader.state(Calls.jobGet, JobGetParams(job: job)),
        runs: loader.list(Calls.jobRuns, JobRunsParams(job: job)),
        accounts: [], sessions: frame.source.store.sessions, now: frame.now(), zone: frame.zone)
    guard case .loaded(let facts, .loaded(let results, let quietSince, let more)) = state else {
        Issue.record("The page is \(state)")
        return
    }
    #expect(facts.name == RecordText("Release watch"))
    #expect(facts.headline.map { line($0) } == "Larkspur 4.2 is out")
    #expect(
        facts.lead.map { line($0) }
            == "It fixes the sign-in loop, and reads only the new config file.")
    #expect(
        facts.coming.map { "\($0.day.text): \(line($0.line))" } == [
            "Today: The next one, at 3:00 PM",
            "Friday: Look for the 4.2.1 fix the makers promised",
            "Later: Compare the new config file with yours",
        ])
    #expect(
        line(facts.reaches) == "It reads files on this Mac and the web, and only writes to you."
            + " It can change files and run commands in the work folder without asking.")
    #expect(quietSince == "Looked 2 times and found nothing new, so no run started.")
    #expect(
        results.map { "\($0.day.text) | \(line($0.line)) | \($0.outcome?.words.text ?? "-")" } == [
            "Today | Larkspur 4.2 is out, with a sign-in fix | Verified",
            "Yesterday | Couldn't finish. The changelog page did not answer | Couldn't finish",
            "Monday | Larkspur 4.1.3 is out | Verified, after 1 repair",
        ])
    #expect(more == .end)
    guard case .reply(let place, _) = results[0].shows,
        case .loaded(let chat) = loader.chatSoFar(place.session)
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
    guard case .drafted(let card) = flow.reviewCard(zone: frame.zone) else {
        Issue.record("The review draws no card")
        return
    }
    #expect(card.lead?.text.isEmpty == false && card.check != nil)
    #expect(card.lines.map(\.name.text) == ["When", "Check"])
    // The yes covers what its runs never ask about, so the card says it.
    #expect(
        flow.reviewReaches(accounts: []).map(line)
            == "It'll read files on this Mac and the web, and only write to you."
            + " It can change files and run commands in the work folder without asking.")
    #expect(
        card.lines.last?.value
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
        case .loaded(let chat) = loader.chatSoFar(session)
    else {
        Issue.record("The picture has no failed run with its timeline")
        return
    }
    #expect(frame.source.store.facts?.offers("sessions") == true)
    let facts = jobFailedFacts(
        failed, items: chat.items, runs: chat.runs, now: frame.now(), zone: frame.zone)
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
        case .loaded(let chat) = loader.chatSoFar(working.session)
    else {
        Issue.record("The picture has no run at work with its timeline")
        return
    }
    let facts = jobLiveFacts(
        working, job: read.job, items: chat.items, runs: chat.runs, now: frame.now(),
        zone: frame.zone)
    #expect(facts.since == "Running now, since 2:15 PM")
    #expect(
        facts.steps.map { line($0.line) } == [
            "Searched work/mail: 12 files", "Read work/mail/new-since-yesterday.mbox",
            "Writing work/inbox-digest.md", "Then its check",
        ])
    #expect(facts.used == "Step 3 of 10. 1 minute of its 5. No money spent.")
}

@MainActor @Test func theModelDownPictureSaysWhichJobWaits() throws {
    let frame = try screenFixture("ModelDown").pictureFrame()
    let loader = frame.source.loader
    #expect(loader.modelDown?.work == .waitsOnThisMac)
    guard case .loaded(let answer) = loader.state(Calls.jobList, JobListParams()),
        let words = jobsWaitingForThisMac(answer.jobs, now: frame.now(), zone: frame.zone)
    else {
        Issue.record("The picture has no job waiting")
        return
    }
    // The picture sets no owner zone, so the time says it is UTC.
    #expect(
        line(words)
            == "tidy-downloads uses the model on this Mac. Its next run, tomorrow 2:00 AM,"
            + " won't happen unless that model is back by then.")
}

@MainActor @Test func theNewJobPictureIsAChatThatAsksToKeepTheJobGoing() throws {
    let frame = try screenFixture("JobNew").pictureFrame()
    let asked = frame.source.store.openQuestions.values.filter {
        $0.session == SessionId(rawValue: "ses_made_up_6")
    }
    #expect(asked.count == 1 && asked.first?.proposesJob != nil)
    // The links are drawn only where the form opens, and the chat plugs in
    // the jobs' parts.
    let offered = Set(frame.source.store.facts?.hello.capabilities ?? [])
    #expect(gate(.jobForm, lines: areaLines, offered: offered, built: [.jobForm]) != .needsNewer)
    guard case .opens(let parts) = gate(.chat, lines: areaLines, offered: offered, built: [.chat])
    else {
        Issue.record("The chat does not open")
        return
    }
    #expect(parts.contains(JobsRoutes.draftLinksPart))
}

@MainActor @Test func theKeptJobPictureSaysThatTheJobIsInJobs() throws {
    let frame = try screenFixture("JobNew.kept").pictureFrame()
    let loader = frame.source.loader
    guard case .loaded(let chat) = loader.chatSoFar(SessionId(rawValue: "ses_made_up_6")),
        case .loaded(let list) = loader.state(Calls.jobList, JobListParams())
    else {
        Issue.record("The chat or the jobs are not read")
        return
    }
    #expect(
        chat.items.contains {
            if case .question(let asked) = $0 { asked.ending == .yes } else { false }
        })
    #expect(list.jobs.map(\.id.rawValue) == ["evening-notes"])
}

@MainActor @Test func theChangedJobPictureOffersToUndoThatChange() throws {
    let frame = try screenFixture("JobNew.changed").pictureFrame()
    let loader = frame.source.loader
    let run = RunId(rawValue: "run_made_up_6")
    guard case .loaded(let chat) = loader.chatSoFar(SessionId(rawValue: "ses_made_up_6")),
        case .question(let asked)? = chat.items.first(where: {
            if case .question = $0 { true } else { false }
        }),
        let draft = asked.proposesJob,
        case .loaded(let job) = loader.state(Calls.jobGet, JobGetParams(job: draft.job.id))
    else {
        Issue.record("The chat or the job is not read")
        return
    }
    #expect(asked.ending == .yes && asked.run == run && draft.before != nil)
    #expect(job.lastChange?.run == run && job.job == draft.job)
}

@MainActor @Test func thePausedJobPictureSaysUntilWhenAndOffersToGoOn() throws {
    let frame = try screenFixture("Job.paused").pictureFrame()
    let loader = frame.source.loader
    let job = JobId(rawValue: "release-watch")
    let state = jobState(
        job: loader.state(Calls.jobGet, JobGetParams(job: job)),
        runs: loader.list(Calls.jobRuns, JobRunsParams(job: job)),
        accounts: [], sessions: frame.source.store.sessions, now: frame.now(), zone: frame.zone)
    guard case .loaded(let facts, _) = state else {
        Issue.record("The page is \(state)")
        return
    }
    #expect(facts.headline.map { line($0) } == "Paused until Monday")
    #expect(facts.goesOnBy == "Resume")
}

@MainActor @Test func theNewJobPictureHasBothHalvesWhileAllIsPaused() throws {
    let frame = try screenFixture("Job.notRunYet").pictureFrame()
    let loader = frame.source.loader
    let job = JobId(rawValue: "release-watch")
    let state = jobState(
        job: loader.state(Calls.jobGet, JobGetParams(job: job)),
        runs: loader.list(Calls.jobRuns, JobRunsParams(job: job)),
        accounts: [], sessions: frame.source.store.sessions, now: frame.now(), zone: frame.zone)
    guard case .loaded(let facts, let results) = state else {
        Issue.record("The page is \(state)")
        return
    }
    let shown = jobPartsShown(facts, results: results, needsYou: nil)
    let layout = jobPageLayout(facts.layout, waitsForYou: false, shown: shown)
    #expect(layout.left.filter(shown.contains) == [.comingUp])
    #expect(layout.right.filter(shown.contains) == [.whatItMayDo])
    let status = frame.source.store.status
    #expect(status?.pausedSince != nil)
    #expect(JobControls.startingWords(status) == JobsWords.startsOnceResumed)
}

@MainActor @Test func theFinishedJobPictureAsksWhetherItIs() throws {
    let frame = try screenFixture("Job.finished").pictureFrame()
    let job = JobId(rawValue: "release-watch")
    guard
        case .waits(let entry)? = needsYouHere(
            .job(job), store: frame.source.store, now: frame.now())
    else {
        Issue.record("Nothing waits on the page")
        return
    }
    #expect(entry.kind == .jobOver)
    guard
        case .loaded(let answer) = frame.source.loader.state(
            Calls.jobGet, JobGetParams(job: job))
    else {
        Issue.record("The job is not read")
        return
    }
    #expect(answer.job.until?.words == "version 4.2 is out")
}

@MainActor @Test func thePictureOfAJobThatKeepsAPageHasThePageAndItsRows() throws {
    let frame = try screenFixture("Job.keeps").pictureFrame()
    let loader = frame.source.loader
    let job = JobId(rawValue: "training-log")
    let state = jobState(
        job: loader.state(Calls.jobGet, JobGetParams(job: job)),
        runs: loader.list(Calls.jobRuns, JobRunsParams(job: job)),
        accounts: [], sessions: frame.source.store.sessions, now: frame.now(), zone: frame.zone)
    guard case .loaded(let facts, let results) = state,
        case .there(let page, opens: .artifact)? = facts.keeps
    else {
        Issue.record("The page is \(state)")
        return
    }
    #expect(facts.headline.map { line($0) } == "Rowing yesterday, 45 minutes")
    #expect(results.shown(nil)?.key != nil)
    #expect(hasPageAndRows(page, loader))
}

@MainActor @Test func openingThePageOfThatPictureGoesToAChatThatCanBeRead() throws {
    let fixture = try screenFixture("Job.keeps")
    let read = fixture.pictureFrame().source.loader.state(
        Calls.jobGet, JobGetParams(job: JobId(rawValue: "training-log")))
    guard case .loaded(let answer) = read else {
        Issue.record("The job is \(read)")
        return
    }
    let chat = try #require(answer.kept?.session?.rawValue)
    #expect(fixture.records.timelines[chat]?.isEmpty == false)
}

@MainActor @Test func thePictureOfTheJobsHasOneThatKeepsAPage() throws {
    let frame = try screenFixture("Jobs.keeps").pictureFrame()
    let loader = frame.source.loader
    let state = jobsListState(
        list: loader.state(Calls.jobList, JobListParams()),
        newest: loader.state(Calls.jobNewest, JobNewestParams()),
        left: [], store: frame.source.store, now: frame.now(), zone: frame.zone)
    guard case .loaded(let page) = state else {
        Issue.record("The list is \(state)")
        return
    }
    let kept = page.cards.compactMap(\.keeps)
    #expect(page.cards.count == 3)
    #expect(kept.count == 1)
    #expect(kept.allSatisfy { hasPageAndRows($0, loader) })
}

@MainActor private func hasPageAndRows(_ page: ArtifactId, _ loader: ReadLoader) -> Bool {
    let open = OpenArtifact(page, loader: loader)
    guard case .loaded = loader.state(Calls.artifactGet, open.read),
        case .loaded = loader.state(Calls.pageRows, PageRowsParams(page: page))
    else { return false }
    return true
}

@MainActor @Test func theMovedPartsPictureDrawsThemWhereTheOwnerPutThem() throws {
    let job = JobId(rawValue: "release-watch")
    let frame = try screenFixture("Job.arranged").pictureFrame()
    guard case .loaded(let answer) = frame.source.loader.state(Calls.jobGet, JobGetParams(job: job))
    else {
        Issue.record("The picture has no job")
        return
    }
    let layout = jobPageLayout(answer.job.layout, waitsForYou: false, shown: nil)
    #expect(layout[.left].first == .comingUp)
    #expect(layout[.right] == [.doneLately])
    #expect(line(layout.name(of: .comingUp)) == "Watch for these")
    #expect(layout.off == [.whatItMayDo])
}

@MainActor @Test func theHowItWorksPictureSaysWhatTheJobWasToldSince() throws {
    let fixture = try screenFixture("JobHow")
    let job = JobId(rawValue: "training-log")
    #expect(fixture.route.route == .jobHow(job))
    let frame = fixture.pictureFrame()
    let loader = frame.source.loader
    guard case .loaded(let answer) = loader.state(Calls.jobGet, JobGetParams(job: job)),
        case .loaded(let accounts) = loader.state(Calls.connectorList, ConnectorListParams())
    else {
        Issue.record("The picture has no job, or no accounts")
        return
    }
    let how = jobHow(
        answer.job, accounts: accounts.connectors, models: loader.ownersModels, zone: frame.zone)
    #expect(how.does.text.hasPrefix("Read my gym emails"))
    #expect(
        how.toldSince.map(\.text.text) == [
            "Count a class I cancel as a rest day.", "Leave out swimming until March.",
        ])
    #expect(how.reads.first?.opens == .connector(server: "gmail"))
    #expect(how.sends.isEmpty)
}

@MainActor @Test func theOfferPicturePutsTheButtonUnderTheAnswer() throws {
    let frame = try screenFixture("Job.offer").pictureFrame()
    guard
        case .loaded(let chat) = frame.source.loader.chatSoFar(
            SessionId(rawValue: "ses_made_up_new"))
    else {
        Issue.record("The picture has no chat")
        return
    }
    let offers = chat.items.compactMap { item -> PageLink? in
        if case .step(let step) = item { step.pages?.first } else { nil }
    }
    #expect(offers.map(\.act) == [.say])
    #expect(offers.map(\.title.text) == ["Always leave out the news page"])
}
