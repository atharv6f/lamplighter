// The job a chat proposes: told from a change to one, and found by its draft
// among the open questions.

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

@Test func onlyAProposalOfAJobThatIsNotThereYetIsANewJob() {
    let chat = "made-up-chat"
    #expect(newJob(in: proposing("made-up-proposal", session: chat)) != nil)
    #expect(newJob(in: proposing("made-up-change", session: chat, changes: true)) == nil)
    #expect(newJob(in: MadeUp.question("made-up-read", session: chat)) == nil)
}

@Test func aProposalIsFoundByItsDraftAmongTheOpenQuestions() {
    let questions = open(
        MadeUp.question("made-up-read", session: "made-up-chat"),
        proposing("made-up-proposal", session: "made-up-chat"))
    #expect(jobsProposal("draft_1", open: questions)?.job.id.rawValue == "evening-notes")
    #expect(jobsProposal("draft_2", open: questions) == nil)
    #expect(jobsProposal("draft_1", open: [:]) == nil)
}
