// The fixture of the page of everything made, drawn into its state as the
// gallery draws it.

import Core
import Foundation
import LinkRecords
import TestKit
import Testing

private let artifacts = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent()  // FixtureTests
    .deletingLastPathComponent()  // Tests
    .deletingLastPathComponent()
    .appendingPathComponent("Fixtures/screens/Artifacts.json")

@MainActor private func cards(_ frame: ShellFrame, _ page: AllArtifacts) -> [ArtifactCardRow] {
    let list = frame.source.loader.list(Calls.artifactAll, page.read)
    let state = allArtifactsState(list, page, now: frame.now(), zone: frame.zone)
    guard case .cards(let rows, isCut: false) = state else { return [] }
    return rows
}

@MainActor @Test func thePictureShowsEveryKindAndWhereEachCameFrom() throws {
    let frame = try Fixture(contentsOf: artifacts).pictureFrame()
    let page = AllArtifacts()
    let rows = cards(frame, page)
    #expect(Set(rows.map(\.artifact.type)) == [.page, .document, .sheet, .whiteboard, .slides])
    #expect(rows.first { $0.artifact.type == .page }?.from == "Kept by a job")
    // The slides of each week stand behind the newest.
    let slides = try #require(rows.first { $0.artifact.type == .slides })
    let earlier = try #require(slides.earlier)
    #expect(earlier.words == "2 earlier")
    page.turn(earlier.made)
    #expect(cards(frame, page).count == rows.count + 2)
}

@MainActor @Test func theCardsPicturesHaveTheirArtifactsToDrawFrom() throws {
    let frame = try Fixture(contentsOf: artifacts).pictureFrame()
    let loader = frame.source.loader
    for row in cards(frame, AllArtifacts()) {
        let open = OpenArtifact(row.id, loader: loader)
        guard case .loaded = loader.state(Calls.artifactGet, open.read) else {
            Issue.record("nothing to draw \(row.artifact.title) from")
            continue
        }
    }
}
