// The artifacts made in a chat, as the list at its head shows them.

import LinkRecords
import TestKit
import Testing

@testable import Core

private let chat = SessionId(rawValue: "s1")

private func made(_ id: String, _ title: String, outside: Bool = false) throws -> FolderArtifact {
    FolderArtifact(
        artifact: Artifact(
            id: ArtifactId(rawValue: id), type: .sheet, title: title, keptHere: false,
            outside: outside, version: 2),
        session: chat, changedAt: try chatRecord("\"2026-12-09T22:15:04Z\""))
}

@Test func theListKeepsTheOrderAndOpensEachBesideTheChat() throws {
    let found = ArtifactOfChatReturns(
        artifacts: try [made("a-1", "Budget", outside: true), made("a-2", "Packing")],
        atPos: 4)
    let rows = chatArtifacts(.loaded(found))
    #expect(rows.map(\.title) == [RecordText("Budget"), RecordText("Packing")])
    #expect(rows.map(\.isOutside) == [true, false])
    #expect(rows.map(\.page).last == .artifact(chat, ArtifactId(rawValue: "a-2")))
    #expect(chatArtifacts(.loading).isEmpty)
}

@Test func theButtonSaysHowMany() {
    #expect(ArtifactWords.count(1).text == "1 artifact")
    #expect(ArtifactWords.count(3).text == "3 artifacts")
}

@MainActor @Test func theListIsReadAgainWhenAnArtifactOrTheChatsChange() throws {
    let row = try #require(readFeedRows.first { $0.read == "artifact.of_chat" })
    let store = Store()
    #expect(row.feeds(.marksMoved(["artifacts"]), .null, store))
    #expect(row.feeds(.marksMoved(["sessions"]), .null, store))
    #expect(!row.feeds(.marksMoved(["jobs"]), .null, store))
}
