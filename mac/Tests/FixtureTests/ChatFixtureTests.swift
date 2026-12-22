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

/// The chat a fixture shows, as its page draws it.
@MainActor private func chat(_ screen: String) throws -> ChatState {
    let fixture = try Fixture(contentsOf: screensFolder.appendingPathComponent(screen + ".json"))
    let frame = fixture.pictureFrame()
    guard case .chat(let session) = frame.navigation.current else {
        Issue.record("\(screen) is not a chat")
        throw FixtureNotAChat()
    }
    let open = OpenChat(session: session, source: frame.source, acts: nil)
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
            "message:itm_made_up_1", "reply:itm_made_up_5", "run:run_made_up_1",
        ])
    guard case .runLine(let line) = state.rows.last else { return }
    #expect(line.verdict == "Done, not verified")
    #expect(line.facts.map(\.words) == ["9 files edited"])
    #expect(state.composer.prompt == "Reply to Lamplighter")
    #expect(state.composer.stops == nil)
}

@MainActor @Test func chatWorkingListsItsStepsAndStopsItsRun() throws {
    let state = try chat("ChatWorking")
    #expect(state.note == "Working, step 3")
    guard case .stepsAtWork(_, let steps) = state.rows.last else {
        Issue.record("no steps at work")
        return
    }
    #expect(steps.done.map(\.lead) == [.words("Searched"), .words("Read 12 files")])
    #expect(steps.done.first?.tail == ": 12 files")
    #expect(steps.now?.lead == .words("Editing"))
    #expect(state.composer.prompt == "Add to this while it works")
    #expect(state.composer.stops == RunId(rawValue: "run_made_up_2"))
}

@MainActor @Test func chatWaitingSaysTheJobItWaitsBehind() throws {
    let state = try chat("ChatWaiting")
    #expect(state.note == "Waiting its turn")
    // An ordinary chat, by day, as the canvas draws it.
    #expect(!state.night)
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
    #expect(details.verdict == "Done, not verified")
    #expect(details.evidence?.text == "All 9 edits went through.")
    guard case .shown(let first, let more, let undone) = details.changes else {
        Issue.record("no changes")
        return
    }
    #expect(first.count == 3)
    #expect(more == 6)
    #expect(undone == nil)
    guard case .listed(let steps) = details.steps else {
        Issue.record("no steps")
        return
    }
    #expect(
        steps.map(\.what) == [
            .words("Searched files"), .words("Read 12 files"), .words("Made 9 edits"),
            .words("Wrote the reply"),
        ])
    #expect(
        details.facts.map(\.name) == ["Model", "Mode", "Took", "Cost", "Left this Mac", "Version"])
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
    #expect(line.verdict == "Stopped, not checked")
    #expect(line.facts.map(\.words) == ["14 changes"])
}

@MainActor @Test func chatFailedSaysWhatDidNotHappenAndTheFirstEvidence() throws {
    let state = try chat("ChatFailed")
    guard case .runLine(let line) = state.rows.dropLast().last else {
        Issue.record("no run line")
        return
    }
    #expect(line.verdict == "Failed")
    #expect(line.facts.map(\.words) == ["6 of 40 edits did not happen"])
    guard case .notice(let evidence) = state.rows.last else { return }
    #expect(evidence.text.text.hasPrefix("The reply above is the model's own account."))
}

@MainActor @Test func chatCapOffersToCarryOnAtTheCap() throws {
    let state = try chat("ChatCap")
    guard case .notice(let notice) = state.rows.dropLast().last else {
        Issue.record("no notice")
        return
    }
    #expect(notice.ending == .capReached(RunId(rawValue: "run_made_up_6")))
    guard case .runLine(let line) = state.rows.last else { return }
    #expect(line.facts.map(\.words) == ["Nothing changed"])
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

@MainActor @Test func chatPrivateIsDarkAndSaysWhatItLeftInTheWorkFolder() throws {
    let state = try chat("ChatPrivate")
    #expect(state.night)
    // The switch in the message box says that it is private.
    #expect(state.note == nil)
    guard case .privateWrote = state.rows.last else {
        Issue.record("no line on the file it wrote")
        return
    }
}

@MainActor @Test func chatSkillNamesTheSkillAndTheCommandAutoLetGo() throws {
    let state = try chat("ChatSkill")
    let asked = state.rows.contains { row in
        if case .asked = row { return true }
        return false
    }
    #expect(asked)
    guard case .runLine(let line) = state.rows.last else { return }
    #expect(line.skills == [SkillName(rawValue: "invoice-names")])
}

@MainActor @Test func chatDiffersSaysTheReplyAndTheRecordDiffer() throws {
    let state = try chat("ChatDiffers")
    guard case .runLine(let line) = state.rows.last else { return }
    #expect(line.differs)
    #expect(line.facts.first?.standsOut == true)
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
            "message:itm_made_up_o1", "reply:itm_made_up_o3", "run:run_made_up_0",
        ])
    #expect(state.stretch?.found == "message:itm_made_up_o1")
    // Its runs were checked, as every run is, so their lines say how.
    let verdicts = state.rows.compactMap { row -> String? in
        if case .runLine(let line) = row { return line.verdict.text }
        return nil
    }
    #expect(verdicts == ["Done, not verified", "Done, not verified"])
}

@MainActor @Test func aChatOpensAtTheTitleOfAQuestionThatWaits() throws {
    let asking = try chat("ChatAsk")
    let question = asking.rows.first { row in
        if case .question = row { true } else { false }
    }
    #expect(question != nil)
    #expect(asking.openQuestion == question?.id)
    #expect(try chat("Chat").openQuestion == nil)
}

/// The source a fixture's screen is drawn from, and its chat.
@MainActor private func chatSource(_ screen: String) throws -> (source: Source, chat: SessionId) {
    let fixture = try Fixture(contentsOf: screensFolder.appendingPathComponent(screen + ".json"))
    let frame = fixture.pictureFrame()
    guard case .chat(let session) = frame.navigation.current else { throw FixtureNotAChat() }
    return (frame.source, session)
}

@MainActor @Test func aChatHasItsPrivateSwitchAndUnderItTheModelItUses() throws {
    let (source, chat) = try chatSource("ChatPrivate")
    let shown = try #require(source.privateSwitch(of: chat))
    #expect(shown.isOn && shown.canTurn)
    #expect(shown.using == RecordText("Qwen4 35B"))
    let (plain, open) = try chatSource("Chat")
    #expect(plain.privateSwitch(of: open)?.isOn == false)
    let (busy, atWork) = try chatSource("ChatWorking")
    #expect(busy.privateSwitch(of: atWork)?.canTurn == false)
}

/// What the chat offers under its newest run, which got no answer.
@MainActor private func offers(_ screen: String) throws -> NoAnswerOffers? {
    let ending = try chat(screen).rows.compactMap { row -> EndingChoices? in
        if case .notice(let notice) = row { notice.ending } else { nil }
    }.last
    guard case .noAnswer(let ended)? = ending else { return nil }
    return try chatSource(screen).source.offers(for: ended, in: chatSource(screen).chat)
}

@MainActor @Test func aRunWithNoAnswerOffersWhatFitsItsReason() throws {
    let credit = try #require(try offers("ChatFailed.outOfCredit"))
    #expect(credit.creditPage == "https://platform.claude.com/settings/billing")
    #expect(credit.paid == nil)
    let limit = try #require(try offers("ChatFailed.planLimit"))
    #expect(limit.creditPage == "https://chatgpt.com/settings/usage")
    #expect(limit.creditWords == PlanWords.usage)
    let stuck = try #require(try offers("ChatPrivate.noAnswer"))
    #expect(stuck.paid?.model == RecordText("Claude Opus 5.6"))
    #expect(stuck.paid?.account == .words("Anthropic"))
}

@MainActor @Test func aChatWithAModelOfItsOwnShowsItInItsMenu() throws {
    let (source, session) = try chatSource("Chat.ownModel")
    let menu = try #require(source.chatModelMenu(of: session))
    #expect(menu.standard == RecordText("Claude Opus 5.6"))
    #expect(menu.own == RecordText("Qwen4 35B") && menu.canChange)
    let list = try #require(source.chatModels(of: session, typed: ""))
    #expect(list.groups.flatMap(\.rows).filter(\.isChosen).map(\.pick) == [.named("local")])
    // A private chat is offered only what is on this Mac.
    let (inPrivate, chat) = try chatSource("ChatPrivate")
    #expect(inPrivate.chatModels(of: chat, typed: "")?.groups.count == 1)
    let failed = try #require(try offers("ChatFailed.ownModel"))
    #expect(failed.standard == RecordText("Claude Opus 5.6") && !failed.changeModel)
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
    // Once Private is on, a model on this Mac answers.
    source.store.applyRead(
        SessionGetReturns(
            session: MadeUp.session(session.rawValue, with: ["private": .bool(true)]), atPos: 900))
    #expect(source.planUsagePage(of: session) == nil)
    let (byKey, other) = try chatSource("Chat")
    #expect(byKey.planUsagePage(of: other) == nil)
}

@MainActor @Test func aChatNamesTheModelItWaitsForAndTheOneThatSteppedIn() throws {
    let (source, session) = try chatSource("ChatWorking.downloading")
    #expect(source.modelWait(of: session)?.name == RecordText("Qwen4 35B"))
    let (atWork, running) = try chatSource("ChatWorking")
    #expect(atWork.modelWait(of: running) == nil)
    guard case .runLine(let line) = try chat("Chat.tookOver").rows.last else {
        Issue.record("no line under the run")
        return
    }
    #expect(line.tookOver.map(atWork.loader.modelName) == RecordText("Qwen4 35B"))
}
