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
    guard case .message(let message) = state.rows.last else {
        Issue.record("no waiting message")
        return
    }
    #expect(message.moment == .waiting(.job(RecordText("inbox-digest"))))
    #expect(state.composer.prompt == "Add to this while it waits")
}
