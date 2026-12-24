// A chat sets up a job while the agent's proposal of one waits in it:
// another question of the chat, or a proposal in another chat, does not make
// it one.

import Core
import Foundation
import LinkRecords
import TestKit
import Testing

/// A question of the chat that proposes a job.
private func proposing(_ id: String, session: String, changes: Bool = false) -> Question {
    let draft = JobsMadeUp.draft("draft_1", job: "evening-notes", checkDrafted: true)
    guard let data = try? JSONEncoder().encode(draft),
        case .object(var written)? = try? JSONDecoder().decode(Json.self, from: data)
    else { preconditionFailure("A draft is written as JSON") }
    if changes { written["before"] = written["job"] }
    return MadeUp.question(id, session: session, with: ["proposes_job": .object(written)])
}

private func open(_ questions: Question...) -> [QuestionId: Question] {
    Dictionary(uniqueKeysWithValues: questions.map { ($0.id, $0) })
}

private let chat = SessionId(rawValue: "made-up-chat")

@Test func aChatSetsUpAJobWhileItsProposalWaits() {
    #expect(
        chatProposesAJob(chat, open: open(proposing("made-up-proposal", session: "made-up-chat"))))
}

@Test func aChatWithNoProposalSetsUpNoJob() {
    let read = MadeUp.question("made-up-read", session: "made-up-chat")
    let elsewhere = proposing("made-up-proposal", session: "made-up-other-chat")
    #expect(!chatProposesAJob(chat, open: open(read, elsewhere)))
    #expect(!chatProposesAJob(chat, open: [:]))
}

@Test func aChangeToAJobOffersNoFormForANewOne() {
    let change = proposing("made-up-change", session: "made-up-chat", changes: true)
    #expect(newJob(in: change) == nil)
    #expect(!chatProposesAJob(chat, open: open(change)))
}

@Test func aProposalIsFoundByItsDraftAmongTheOpenQuestions() {
    let questions = open(
        MadeUp.question("made-up-read", session: "made-up-chat"),
        proposing("made-up-proposal", session: "made-up-chat"))
    #expect(jobsProposal("draft_1", open: questions)?.job.id.rawValue == "evening-notes")
    #expect(jobsProposal("draft_2", open: questions) == nil)
    #expect(jobsProposal("draft_1", open: [:]) == nil)
}
