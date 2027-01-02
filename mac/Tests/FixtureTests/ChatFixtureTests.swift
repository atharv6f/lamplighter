// The chat's fixtures drawn into the chat's page, as the gallery draws
// them: a run that ended with its line from the ledger, a run at work with
// its steps and its stop, and a message waiting behind a job.

import Core
import Foundation
import LinkRecords
import TestKit
import Testing

private let screensFolder = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent()  // FixtureTests
    .deletingLastPathComponent()  // Tests
    .deletingLastPathComponent()
    .appendingPathComponent("Fixtures/screens")

/// The chat a fixture shows, as its page draws it, in the version of the
/// message given.
@MainActor private func chat(_ screen: String, version: String? = nil) throws -> ChatState {
    let fixture = try Fixture(contentsOf: screensFolder.appendingPathComponent(screen + ".json"))
    let frame = fixture.pictureFrame()
    let session: SessionId
    switch frame.navigation.current {
    case .chat(let shown), .artifact(let shown, _): session = shown
    default:
        Issue.record("\(screen) is not a chat")
        throw FixtureNotAChat()
    }
    let open = OpenChat(session: session, source: frame.source, acts: nil)
    if let version { open.show(version: ItemId(rawValue: version)) }
    guard case .shown(let state) = open.page else {
        Issue.record("\(screen) does not draw its chat")
        throw FixtureNotAChat()
    }
    return state
}

private struct FixtureNotAChat: Error {}

@MainActor @Test func chatIsARunThatEndedWithItsLineFromTheLedger() throws {
    let state = try chat("Chat")
    #expect(state.title == .named(RecordText("Invoices for 2026")))
    #expect(state.note == nil)
    #expect(
        state.rows.map(\.id) == [
            "message:itm_made_up_1", "work:itm_made_up_2", "reply:itm_made_up_5",
            "run:run_made_up_1",
        ])
    guard case .runLine(let line) = state.rows.last else { return }
    #expect(line.result == nil)
    #expect(line.changed?.words == "9 files edited")
    #expect(state.composer.prompt == "Reply to Lamplighter")
    #expect(state.composer.stops == nil)
}

@MainActor @Test func whatTheModelWroteOnItsWayIsAmongTheStepsOnceItAnswered() throws {
    let state = try chat("Chat.steps")
    #expect(
        state.rows.map(\.id) == [
            "message:itm_made_up_1", "work:itm_made_up_2", "reply:itm_made_up_5",
            "run:run_made_up_1",
        ])
    guard case .work(let work) = state.rows[1], case .reply(let reply) = state.rows[2] else {
        Issue.record("no steps above the answer")
        return
    }
    #expect(
        work.groups.map { $0.said?.text.prefix(12) } == ["I'll look at", nil, "Nine of thes"])
    #expect(reply.text.text.hasPrefix("Done."))
}

@MainActor @Test func chatWorkingListsItsStepsAndStopsItsRun() throws {
    let state = try chat("ChatWorking")
    // The page shows the work, so nothing beside the title says it too.
    #expect(state.note == nil)
    // What the model wrote on its way parts the steps before it, which are
    // folded, from those it is at.
    #expect(
        state.rows.map(\.id) == [
            "message:itm_made_up_1", "work:itm_made_up_2", "reply:itm_made_up_3/said",
            "work:itm_made_up_3",
        ])
    guard case .work(let before) = state.rows[1], case .work(let now) = state.rows[3] else {
        Issue.record("no steps above and below what the model wrote")
        return
    }
    #expect(before.groups.map(\.line.lead) == [.words("Searched"), .words("Read 12 files")])
    #expect(before.folded == 2)
    #expect(now.groups.map(\.line.lead) == [.words("Editing")])
    #expect(now.groups.map(\.line.atWork) == [true])
    #expect(now.folded == 0)
    #expect(state.composer.prompt == "Add to this while it works")
    #expect(state.composer.stops == RunId(rawValue: "run_made_up_2"))
}

@MainActor @Test func aRunInTheOwnersAccountsReadsAsPlainSteps() throws {
    let atWork = try chat("ChatWorking.accounts")
    guard case .work(let work) = atWork.rows.last else {
        Issue.record("no steps above a line at work")
        return
    }
    #expect(
        work.groups.map(\.line.lead) == [
            .words("Searched Gmail for"), .words("Read 2 emails"), .words("Checked Calendar"),
            .words("Saving a draft:"),
        ])
    #expect(
        work.groups.map(\.thought?.words) == [
            "Thought for 4 s", "Thought for 2 s", "Thought for 3 s", "Thought for 5 s",
        ])
    let ended = try chat("Chat.accounts")
    guard case .runLine(let line) = ended.rows.last, case .work(let done) = ended.rows[1] else {
        Issue.record("no steps, or no line for the run")
        return
    }
    #expect(done.summary.completed == "Completed 3 steps")
    #expect(
        done.groups.map(\.thought?.words)
            == ["Thought for 4 s", "Thought for 5 s", "Thought for 5 s"])
    // Nothing of it can be put back, so no card offers to.
    #expect(line.changed == nil)
}

@MainActor @Test func aChangedMessageShowsInItsPlaceWithItsVersions() throws {
    let state = try chat("Chat.changed")
    #expect(
        state.rows.map(\.id).filter { !$0.hasPrefix("run:") } == [
            "message:itm_made_up_1", "reply:itm_made_up_2", "message:itm_made_up_5",
            "reply:itm_made_up_6",
        ])
    #expect(!state.isEarlierVersion)
    let earlier = try chat("Chat.earlierVersion", version: "itm_made_up_3")
    #expect(
        earlier.rows.map(\.id).filter { !$0.hasPrefix("run:") } == [
            "message:itm_made_up_1", "reply:itm_made_up_2", "message:itm_made_up_3",
            "reply:itm_made_up_4",
        ])
    #expect(earlier.isEarlierVersion)
}

@MainActor @Test func aMessagesBoxListsWhatWasChangedSince() throws {
    let file = screensFolder.appendingPathComponent("Chat.changingAndUndoing.json")
    let frame = try Fixture(contentsOf: file).pictureFrame()
    guard case .chat(let session) = frame.navigation.current else { throw FixtureNotAChat() }
    let open = OpenChat(session: session, source: frame.source, acts: frame.acts)
    open.change(ItemId(rawValue: "itm_made_up_1"))
    let since = try #require(open.edit?.since)
    #expect(since.changes?.words == "2 files, 1 event added")
    #expect(since.staying.map(\.why) == ["Stays as it is:", "Can't be undone:"])
}

/// "Try again" open under the newest answer of a fixture's chat.
@MainActor private func tryingAgain(_ screen: String) throws -> OpenChat {
    let file = screensFolder.appendingPathComponent(screen + ".json")
    let frame = try Fixture(contentsOf: file).pictureFrame()
    guard case .chat(let session) = frame.navigation.current else { throw FixtureNotAChat() }
    let open = OpenChat(session: session, source: frame.source, acts: frame.acts)
    #expect(frame.source.answersInOtherWays)
    guard case .shown(let state) = open.page, case .runLine(let line)? = state.rows.last else {
        throw FixtureNotAChat()
    }
    open.openAgain(line)
    return open
}

@MainActor @Test func theMenuOfTryAgainHoldsItsWaysAndWhatItUndoes() throws {
    let again = try #require(try tryingAgain("Chat.tryingAgain").again)
    #expect(again.ways == [.longer(.deep), .shorter, .explained])
    #expect(again.since?.changes?.words == "2 files, 1 event added")
    #expect(again.models != nil)
}

@MainActor @Test func tryAgainMarksTheModelThatAnswered() throws {
    let models = try #require(try tryingAgain("Chat.tryingAgainModels").again?.models)
    #expect(!models.isLong)
    let rows = models.groups.flatMap(\.rows)
    #expect(rows.count == 4)
    #expect(rows.filter(\.isChosen).map(\.name) == [RecordText("Qwen4 35B")])
}

@MainActor @Test func tryAgainAsksBeforeAChatOnThisMacIsSent() throws {
    let open = try tryingAgain("ChatOnThisMac.tryingAgain")
    #expect(open.asksFirst(.by("claude-opus-5-6")))
    #expect(open.again?.asked?.sends.isWholeChat == true)
    #expect(!open.asksFirst(.by("local")) && !open.asksFirst(.shorter))
}

@MainActor @Test func aChangedArtifactHasItsLowCardUnderTheAnswerThatChangedIt() throws {
    let cards = try chat("Chat.madeAndChanged").rows.compactMap { row in
        if case .artifact(let card) = row { card } else { nil }
    }
    #expect(cards.map(\.id.rawValue) == ["a-00000000000a", "a-00000000000a"])
    #expect(cards.map(\.changedBy) == [nil, .run(RunId(rawValue: "run_made_up_2"))])
}

@MainActor @Test func aHeldRunSaysWhatItWaitsForAndNeverThatItWorks() throws {
    let state = try chat("ChatWorking.held")
    #expect(state.note == nil)
    guard case .working(let working) = state.rows.last else {
        Issue.record("no line for the run")
        return
    }
    #expect(working.held?.lead == .words("Fetch a web page"))
    #expect(working.held?.target?.text == "made-up.example/ferries")
}

@MainActor @Test func aRunWaitingForASignInNamesTheAccountAndNeverSaysItWorks() throws {
    let state = try chat("ChatWorking.signIn")
    #expect(state.note == nil)
    guard case .working(let working) = state.rows.last else {
        Issue.record("no line for the run")
        return
    }
    #expect(working.held == nil)
    #expect(working.signIns.map(\.server) == ["google-calendar"])
    #expect(state.composer.prompt == "Add to this while it waits")
}

@MainActor @Test func chatWaitingSaysTheJobItWaitsBehind() throws {
    let state = try chat("ChatWaiting")
    #expect(state.note == nil)
    guard case .message(let message) = state.rows.last else {
        Issue.record("no waiting message")
        return
    }
    #expect(message.moment == .waiting(.job(RecordText("inbox-digest"))))
    #expect(state.composer.prompt == "Add to this while it waits")
}

/// The side panel a fixture's route opens beside its chat.
@MainActor private func panel(_ screen: String) throws -> ChatPanel {
    let fixture = try Fixture(contentsOf: screensFolder.appendingPathComponent(screen + ".json"))
    let frame = fixture.pictureFrame()
    let route = frame.navigation.current
    guard let place = ChatPanelPlace(route), let session = chatSession(of: route) else {
        Issue.record("\(screen) opens no panel")
        throw FixtureNotAChat()
    }
    return chatPanel(place, session: session, loader: frame.source.loader)
}

@MainActor @Test func chatDetailsListsTheRunAsTheRecordHasIt() throws {
    guard case .details(let details) = try panel("ChatDetails") else {
        Issue.record("no details")
        return
    }
    #expect(details.result == nil)
    guard case .shown(let first, let more, let undone) = details.changes else {
        Issue.record("no changes")
        return
    }
    #expect(first.count == 3)
    #expect(more == 6)
    #expect(undone == nil)
    #expect(first.map(\.kind) == [.edit, .edit, .edit])
    guard case .shown(let use) = details.use else {
        Issue.record("what it took is not shown")
        return
    }
    #expect(use.figures.map(\.name) == ["Time", "Waiting for you"])
    #expect(use.sources.count == 12)
    #expect(
        use.steps.map(\.name) == [
            .words("Thinking and writing"), .words("Made 9 edits"), .words("Read 12 files"),
            .words("Searched files"),
        ])
}

@MainActor @Test func theDetailsOfAnEverydayRunNameItsEventAndItsDraft() throws {
    guard case .details(let details) = try panel("ChatDetails.accounts") else {
        Issue.record("no details")
        return
    }
    guard case .shown(let use) = details.use else {
        Issue.record("what it took is not shown")
        return
    }
    #expect(
        use.figures.map { $0.name.text + " " + $0.value.text }
            == ["Cost $0.02", "Time 16 seconds", "Waiting for you None"])
    #expect(details.tokens?.fromCache == "94%")
    guard case .shown(let first, _, _) = details.changes else {
        Issue.record("no changes")
        return
    }
    #expect(first.map(\.line.lead) == [.words("Added to Calendar:"), .words("Saved a draft:")])
    #expect(first.map(\.kind) == [.calendar, .mail])
    #expect(details.tracePort == 6006)
}

@MainActor @Test func aWholeChatsDetailsAddUpItsAnswers() throws {
    guard case .chat(let use) = try panel("ChatDetails.wholeChat") else {
        Issue.record("no details of the chat")
        return
    }
    #expect(use.figures.map(\.value) == ["$0.18", "4 min", "1 min"])
    #expect(use.answers.map(\.took) == ["$0.02", "$0.06", "$0.09", "$0.01"])
    #expect(use.sources.count == 4)
    #expect(use.created.map(\.title.text) == ["Dinner with Sam: the plan"])
}

@MainActor @Test func chatStepShowsTheCallAndItsResultAsSaved() throws {
    guard case .step(let step) = try panel("ChatStep") else {
        Issue.record("no step")
        return
    }
    #expect(step.title == "Step 1 of 4")
    #expect(step.arguments.count == 3)
    #expect(step.result?.cut == true)
    #expect(step.next?.words == "Step 2")
}

@MainActor @Test func chatUndoShowsThePlanInItsThreeGroups() throws {
    let fixture = try Fixture(contentsOf: screensFolder.appendingPathComponent("ChatUndo.json"))
    let frame = fixture.pictureFrame()
    guard case .undoPlan(let session, let run) = frame.navigation.current else {
        Issue.record("ChatUndo opens no undo")
        return
    }
    let undo = ChatUndo(session: session, run: run, loader: frame.source.loader, acts: nil)
    guard case .plan(let plan) = undo.page else {
        Issue.record("no plan")
        return
    }
    #expect(plan.groups.map(\.lines.count) == [7, 2, 0])
    #expect(plan.yes == "Undo 7 changes")
}

@MainActor @Test func chatChangesListsEachActionWithItsPaths() throws {
    guard case .changes(.shown(let rows)) = try panel("ChatChanges") else {
        Issue.record("no changes")
        return
    }
    #expect(rows.count == 9)
    guard case .shown(let paths, _) = rows.first?.paths else {
        Issue.record("no paths")
        return
    }
    #expect(paths.map(\.what) == ["Changed"])
    // The file is the action's own target, so it is not named twice.
    #expect(paths.first?.path == .some(nil))
    #expect(paths.first?.before != nil)
}

@MainActor @Test func chatStoppedOffersItsThreeControlsUnderTheHarnessSentence() throws {
    let state = try chat("ChatStopped")
    #expect(state.note == "Has read outside text")
    guard case .notice(let notice) = state.rows.dropLast().last else {
        Issue.record("no notice")
        return
    }
    #expect(notice.ending == .stopped(RunId(rawValue: "run_made_up_9"), undo: 14))
    guard case .runLine(let line) = state.rows.last else { return }
    #expect(line.result == nil)
    #expect(line.changed == nil)
}

@MainActor @Test func chatFailedSaysWhatDidNotHappenAndTheFirstEvidence() throws {
    let state = try chat("ChatFailed")
    guard case .runLine(let line) = state.rows.last else {
        Issue.record("no run line")
        return
    }
    #expect(line.result?.words == "Change failed")
    #expect(line.failed == "6 of 40 edits didn't happen")
    guard case .evidence(let evidence)? = line.note else {
        Issue.record("no reason under the line")
        return
    }
    #expect(evidence.text.hasPrefix("The reply above is the model's own account."))
}

@MainActor @Test func chatCapOffersToCarryOnAtTheCap() throws {
    let state = try chat("ChatCap")
    guard case .notice(let notice) = state.rows.dropLast().last else {
        Issue.record("no notice")
        return
    }
    #expect(notice.ending == .capReached(RunId(rawValue: "run_made_up_6")))
    guard case .runLine(let line) = state.rows.last else { return }
    #expect(line.result?.words == "Limit reached")
    #expect(line.changed == nil)
}

@MainActor @Test func chatResumedSaysWhereItCarriedOnAndMarksTheRepeat() throws {
    let state = try chat("ChatResumed")
    #expect(state.rows.map(\.id).contains("line:itm_made_up_42"))
    let repeated = state.rows.contains { row in
        if case .reply(let reply) = row { return reply.maybeRepeat }
        return false
    }
    #expect(repeated)
}

@MainActor @Test func aChatOnThisMacSaysNothingOfItAndEndsWithTheRunsLine() throws {
    let state = try chat("ChatOnThisMac")
    #expect(state.note == nil)
    guard case .runLine(let line) = state.rows.last else {
        Issue.record("a row stands under the run's line")
        return
    }
    #expect(line.changed?.words == "1 file written")
}

@MainActor @Test func chatSkillNamesTheSkillAndTheCommandItRan() throws {
    let state = try chat("ChatSkill")
    let lines = state.rows.flatMap { row in
        if case .work(let work) = row { return work.groups.map(\.line) }
        return []
    }
    #expect(lines.last?.lead == .words("Ran"))
    #expect(lines.last?.target?.text == "python3 name_invoices.py work/invoices/2026")
    // Nobody was asked, so the line claims no answer. The rule that let it
    // go ahead is said in the step in full.
    #expect(lines.last?.aside == nil)
    guard case .runLine(let line) = state.rows.last else { return }
    #expect(line.skills == [SkillName(rawValue: "invoice-names")])
}

@MainActor @Test func chatDiffersSaysTheReplyAndTheRecordDiffer() throws {
    let state = try chat("ChatDiffers")
    guard case .runLine(let line) = state.rows.last else { return }
    #expect(line.result?.look == .doubt)
    #expect(line.result?.words == "Nothing was changed")
    #expect(line.changed == nil)
}

@MainActor @Test func aSearchHitOpensTheStretchAroundItWithTheNewestLeftOut() throws {
    let fixture = try Fixture(
        contentsOf: screensFolder.appendingPathComponent("Chat.around.json"))
    let frame = fixture.pictureFrame()
    guard case .chatAround(let session, let item, _) = frame.navigation.current else {
        Issue.record("Chat.around is not a stretch")
        return
    }
    let open = OpenChat(session: session, source: frame.source, acts: nil)
    guard case .shown(let state) = open.stretch(around: item) else {
        Issue.record("Chat.around does not draw its stretch")
        return
    }
    #expect(
        state.rows.map(\.id) == [
            "message:itm_made_up_o0", "reply:itm_made_up_o0r", "run:run_made_up_00",
            "message:itm_made_up_o1", "work:itm_made_up_o2", "reply:itm_made_up_o3",
            "run:run_made_up_0",
        ])
    #expect(state.stretch?.found == "message:itm_made_up_o1")
}

@MainActor @Test func aQuestionThatWaitsStandsOverTheMessageBox() throws {
    let asking = try chat("ChatAsk")
    // A message sent now closes the question, and the box says so.
    #expect(asking.composer.prompt == "Send a message instead of answering")
    #expect(asking.composer.stops != nil)
    let (source, session) = try chatSource("ChatAsk")
    guard
        case .question = questionsNeed(
            of: session, store: source.store, now: Date(timeIntervalSince1970: 1_796_825_704))
    else {
        Issue.record("The question is not over the message box")
        return
    }
    let (quiet, other) = try chatSource("Chat")
    #expect(
        questionsNeed(
            of: other, store: quiet.store, now: Date(timeIntervalSince1970: 1_796_825_704)) == nil)
}

@MainActor @Test func eachThingAChatAsksHasItsCard() throws {
    func need(_ screen: String) throws -> QuestionsNeed? {
        let (source, session) = try chatSource(screen)
        return questionsNeed(
            of: session, store: source.store, now: Date(timeIntervalSince1970: 1_796_825_704))
    }
    guard case .question(let several) = try need("ChatAsk.several"),
        case .choice(let choice) = try need("ChatAsk.choice")
    else {
        Issue.record("A card is missing")
        return
    }
    #expect(several.changes.count == 3)
    guard case .question(let command) = try need("ChatAsk.always") else {
        Issue.record("The command's card is missing")
        return
    }
    #expect(command.always == ["sips", "*"])
    guard case .question(let folder) = try need("ChatAsk.folder") else {
        Issue.record("The folder's card is missing")
        return
    }
    #expect(folder.opens?.access == .change)
    guard case .question(let sent) = try need("ChatAsk.sends") else {
        Issue.record("The card of a send is missing")
        return
    }
    #expect(sent.seenByOthers == true)
    #expect(choice.answers.count == 2)
    #expect(try need("Chat.handed") == nil)
    let handed = try chat("Chat.handed").rows.contains { row in
        if case .handed = row { true } else { false }
    }
    #expect(handed)
    let lines = try chat("Chat.undoEach").rows.compactMap { row in
        if case .runLine(let line) = row { line } else { nil }
    }
    #expect(lines.map(\.listsUndo) == [true])
}

@MainActor @Test func theOfferAndTheReminderAreInTheirPictures() throws {
    let offers = try chat("Chat.offer").rows.compactMap { row in
        if case .keepGoing(let offer) = row { offer } else { nil }
    }
    #expect(offers.map(\.title.text) == ["Keep doing this every Wednesday until "])
    let lines = try chat("Chat.reminder").rows.compactMap { row in
        if case .runLine(let line) = row { line } else { nil }
    }
    #expect(lines.map(\.listsUndo) == [true])
}

/// The source a fixture's screen is drawn from, and its chat.
@MainActor private func chatSource(_ screen: String) throws -> (source: Source, chat: SessionId) {
    let fixture = try Fixture(contentsOf: screensFolder.appendingPathComponent(screen + ".json"))
    let frame = fixture.pictureFrame()
    guard case .chat(let session) = frame.navigation.current else { throw FixtureNotAChat() }
    return (frame.source, session)
}

/// What the chat offers over its message box for its newest run, which got no answer.
@MainActor private func offers(_ screen: String) throws -> NoAnswerOffers? {
    guard case .noAnswer(let ended)? = try chat(screen).stuck?.ending else { return nil }
    return try chatSource(screen).source.offers(for: ended, in: chatSource(screen).chat)
}

@MainActor @Test func aRunWithNoAnswerOffersWhatFitsItsReason() throws {
    let credit = try #require(try offers("ChatFailed.outOfCredit"))
    #expect(credit.creditPage == "https://platform.claude.com/settings/billing")
    #expect(credit.other == nil)
    let limit = try #require(try offers("ChatFailed.planLimit"))
    #expect(limit.creditPage == "https://chatgpt.com/settings/usage")
    #expect(limit.creditWords == PlanWords.usage)
    let stuck = try #require(try offers("ChatOnThisMac.noAnswer"))
    #expect(stuck.other?.model == RecordText("Claude Opus 5.6"))
    #expect(stuck.other?.sentTo?.account == .words("Anthropic"))
}

@MainActor @Test func aChatWithAModelOfItsOwnShowsItInItsMenu() throws {
    let (source, session) = try chatSource("Chat.ownModel")
    let menu = try #require(source.answerMenu(of: session, picked: HowPicked(), typed: ""))
    #expect(menu.model == RecordText("Qwen4 35B") && menu.canPick)
    let groups = try #require(menu.list?.groups)
    #expect(groups.flatMap(\.rows).filter(\.isChosen).map(\.pick) == [.named("local")])
    // A chat on this Mac may be given a paid one too, and names whose it is.
    let (here, chat) = try chatSource("ChatOnThisMac")
    let kept = try #require(here.answerMenu(of: chat, picked: HowPicked(), typed: "claude"))
    #expect(kept.model == RecordText("Qwen4 35B"))
    #expect(kept.list?.groups.isEmpty == false)
    let failed = try #require(try offers("ChatFailed.ownModel"))
    #expect(failed.other?.model == RecordText("Claude Opus 5.6") && failed.changeModel == nil)
}

@MainActor @Test func theModelsAnsweringAChatStartWithItsOwn() throws {
    let (source, session) = try chatSource("Chat.ownModel")
    #expect(
        source.modelsAnswering(own: source.store.sessions[session]?.model, isKept: false).map(
            \.name) == ["local"])
    // A chat not started yet goes by the settings.
    let new = source.modelsAnswering(own: nil).map(\.name)
    #expect(new == ["claude-opus-5-6", "local"])
}

/// Gives one chat of a source a model of its own.
@MainActor private func give(_ own: String, to session: SessionId, in source: Source) throws {
    let chat = try #require(source.store.sessions[session])
    let changed = MadeUp.session(
        session.rawValue, with: ["model": .string(own), "state": .string(chat.state.rawValue)])
    source.store.applyRead(SessionGetReturns(session: changed, atPos: 900))
}

@MainActor @Test func whatAChatSaysOfItsModelIsOfItsOwn() throws {
    let (onPlan, chat) = try chatSource("Chat.usingPlan")
    try give("local", to: chat, in: onPlan)
    #expect(onPlan.planUsagePage(of: chat) == nil)
    let (waiting, other) = try chatSource("ChatWorking.downloading")
    try give("claude-opus-5-6", to: other, in: waiting)
    #expect(waiting.modelWait(of: other) == nil)
}

@MainActor @Test func aChatThatUsesAChatGptPlanHasThePageAboutItsUsage() throws {
    let (source, session) = try chatSource("Chat.usingPlan")
    #expect(source.planUsagePage(of: session) == "https://chatgpt.com/settings/usage")
    // A chat kept on this Mac goes on with a model here.
    source.store.applyRead(
        SessionGetReturns(
            session: MadeUp.session(session.rawValue, with: ["kept_here": .bool(true)]), atPos: 900)
    )
    #expect(source.planUsagePage(of: session) == nil)
    let (byKey, other) = try chatSource("Chat")
    #expect(byKey.planUsagePage(of: other) == nil)
}

@MainActor @Test func aChatNamesTheModelItWaitsForAndTheOneThatSteppedIn() throws {
    let (source, session) = try chatSource("ChatWorking.downloading")
    #expect(source.modelWait(of: session)?.name == RecordText("Qwen4 35B"))
    // The card says what is going on, and no line says that a model works.
    let waits = try chat("ChatWorking.downloading")
    #expect(waits.rows.count == 1)
    #expect(waits.composer.prompt == "Add to this while it waits")
    let (atWork, running) = try chatSource("ChatWorking")
    #expect(atWork.modelWait(of: running) == nil)
    guard case .runLine(let line) = try chat("Chat.tookOver").rows.last else {
        Issue.record("no line under the run")
        return
    }
    #expect(line.tookOver.map(atWork.loader.modelName) == RecordText("Qwen4 35B"))
}

@MainActor @Test func aCommentsRowsStandAmongTheChatsWithTheirAnswers() throws {
    let rows = try chat("Chat.manyComments").rows.compactMap { row -> CommentRow? in
        if case .comment(let comment) = row { comment } else { nil }
    }
    #expect(rows.count == 4)
    #expect(rows.filter { $0.answer == nil }.count == 1)
    #expect(rows.first?.label == RecordText("What to ask"))
}

@MainActor @Test func aThoughtStandsUnderTheStepsItFollows() throws {
    let rows = try chat("ChatWorking.thinking").rows
    guard case .working(let working) = rows.last, case .work = rows.dropLast().last else {
        Issue.record("no line at work under the steps")
        return
    }
    #expect(working.showsThinking)
    #expect(!working.showsText)
}
