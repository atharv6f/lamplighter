// The page of a job's question over the board: which question the fixture
// opens, and that the page draws it only while it is a job's open question.

import LinkRecords
import Testing

@testable import Core

@MainActor @Test func theAskPageDrawsAJobsQuestionOnlyWhileItIsOpen() {
    let id = QuestionId(rawValue: "q_rota")
    let question = ActivityMadeUp.question("q_rota", session: "ses_rota", job: "flat-rota")
    let store = Store()
    store.openQuestions = [id: question]
    #expect(
        activityAskState(id, store: store)
            == ActivityAskState(job: JobId(rawValue: "flat-rota"), question: question))
    // Answered, closed or set aside: it leaves the open questions, and the
    // page gives the board back.
    #expect(activityAskState(id, store: Store()) == nil)
    // A chat's question is answered in its chat, not here.
    let chats = Store()
    chats.openQuestions = [
        id: ActivityMadeUp.question("q_rota", session: "ses_fix", job: nil)
    ]
    #expect(activityAskState(id, store: chats) == nil)
}

@Test func aPictureOpensTheQuestionItsFixtureNames() {
    #expect(activityAsking(.string("qst_rota")) == QuestionId(rawValue: "qst_rota"))
    #expect(activityAsking(.object(["question": .string("qst_rota")])) == nil)
    #expect(activityAsking(nil) == nil)
}

@Test func theAskPageIsOnTheBoardsLine() {
    let line = ActivityRoutes.lines.first { $0.route == .activity }
    #expect(line?.screens.contains("ActivityAsk") == true)
}
