// A card on the page of all artifacts keeps to its place in the row, however
// long the words on it are.

import AppKit
import Core
import Design
import Foundation
import LinkRecords
import SwiftUI
import TestKit
import Testing

@testable import Screens

private let artifacts = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent()  // ScreensTests
    .deletingLastPathComponent()  // Tests
    .deletingLastPathComponent()
    .appendingPathComponent("Fixtures/screens/Artifacts.json")

@MainActor @Test func longWordsNeverMakeACardWiderThanItsPlace() throws {
    _ = Typefaces.load()
    let long = String(repeating: "made-up words ", count: 12)
    let listed = ListedArtifact(
        artifact: Artifact(
            id: ArtifactId(rawValue: "a-000000000001"), type: .page, title: long, keptHere: false,
            outside: false, version: 1),
        changedAt: Time(text: "2026-01-11T10:00:00Z")!,
        line: MarkedText(text: long, source: .outside, unseen: [], cut: false))
    let answer = ArtifactAllReturns(artifacts: [listed], rev: Rev(rawValue: "r"), atPos: 1)
    let context = ShellWindow.picture(of: try Fixture(contentsOf: artifacts).pictureFrame()).context
    let state = allArtifactsState(
        .loaded(PagedList(pages: [answer], more: .end)), AllArtifacts(search: "words"),
        now: context.now(), zone: context.zone)
    guard case .cards(let rows, _) = state else {
        Issue.record("There is no card: \(state)")
        return
    }
    let place = CGSize(width: 240, height: 400)
    let tile = ArtifactTile(
        row: try #require(rows.first), page: AllArtifacts(), context: context)
    #expect(NSHostingController(rootView: tile).sizeThatFits(in: place).width <= place.width)
}
