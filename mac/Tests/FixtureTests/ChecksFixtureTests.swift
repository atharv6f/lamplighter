// The made-up pictures of checks: the question before one, its card, its row in the
// chat, once it is over, and the list under the jobs.

import Foundation
import LinkRecords
import TestKit
import Testing

@testable import Core

private let chat = SessionId(rawValue: "ses_made_up_6")

@MainActor private func rows(_ screen: String) throws -> (frame: ShellFrame, rows: [ChatRow]) {
    let frame = try screenFixture(screen).pictureFrame()
    let page = chatPage(
        ChatInputs(
            session: chat, sessionRead: .loaded(InTheStore()),
            timelineRead: .loaded(InTheStore()), sends: [], leftAlone: []),
        store: frame.source.store)
    guard case .shown(let state) = page else { return (frame, []) }
    return (frame, state.rows)
}

@MainActor private func need(_ screen: String) throws -> QuestionsNeed? {
    let frame = try screenFixture(screen).pictureFrame()
    return questionsNeed(of: chat, store: frame.source.store, now: frame.now())
}

@MainActor @Test func theQuestionPicturesSayTheirPlaceOrTakeSeveral() throws {
    guard case .choice(let first) = try need("ChatAsk.numbered"),
        case .choice(let several) = try need("ChatAsk.choiceSeveral")
    else {
        Issue.record("A question is missing")
        return
    }
    #expect(choiceNumber(first) == "1 of 2" && first.several != true)
    #expect(choiceNumber(several) == nil && several.several == true)
}

@MainActor @Test func theCheckPictureHasItsSentenceUnderTheAnswers() throws {
    guard case .question(let asked) = try need("JobNew.check") else {
        Issue.record("The card is missing")
        return
    }
    let plan = try #require(asked.proposesJob.flatMap(checkPlan))
    #expect(plan.sentence.count == 13 && plan.rows.count == 1 && plan.lastMonth != nil)
    #expect(asked.level == .press)
    let answered = try rows("JobNew.check").rows.compactMap { row in
        if case .message(let message) = row { message.asked?.text } else { nil }
    }
    // The other was typed, so its question stands by itself.
    #expect(answered == ["What should reach you?"])
}

@MainActor @Test func theRunningCheckPicturesHaveItsRow() throws {
    for (screen, over) in [("JobNew.checkOn", nil), ("JobNew.checkOver", "the lease is signed")] {
        let (frame, shown) = try rows(screen)
        let checks = shown.compactMap {
            if case .keptCheck(let kept) = $0 { kept.job } else { nil }
        }
        #expect(checks == [JobId(rawValue: "the-lease")], "\(shown.map(\.id))")
        guard
            case .loaded(let list) = frame.source.loader.state(Calls.jobList, JobListParams())
        else {
            Issue.record("The jobs are not read")
            return
        }
        #expect(list.jobs.map(\.watch?.over) == [over])
        let asked = checksToAskAbout(
            shown, in: .loaded(list), now: frame.now(), zone: frame.zone)
        #expect(asked == (over == nil ? [] : checks))
    }
}

@MainActor @Test func theJobsPictureListsTheChecksUnderTheCards() throws {
    let frame = try screenFixture("Jobs.checks").pictureFrame()
    let loader = frame.source.loader
    let state = jobsListState(
        list: loader.state(Calls.jobList, JobListParams()),
        newest: loader.state(Calls.jobNewest, JobNewestParams()),
        left: [], store: frame.source.store, now: frame.now(), zone: frame.zone)
    guard case .loaded(let page) = state else {
        Issue.record("The list is \(state)")
        return
    }
    #expect(page.checks.map(\.needsYou) == [true, false, false, false])
    #expect(page.checks.map(\.power.isOn) == [true, true, true, false])
    #expect(page.checks.first?.id == JobId(rawValue: "the-lease"))
    #expect(!page.cards.isEmpty && !page.finished.isEmpty)
}
