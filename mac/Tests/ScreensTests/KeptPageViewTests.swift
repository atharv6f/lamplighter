// A page a job keeps up to date, where it is seen without being opened: on the
// job's own page, and as a picture on a card.

import AppKit
import Core
import Foundation
import LinkRecords
import TestKit
import Testing

@testable import Screens

private let screens = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent()  // ScreensTests
    .deletingLastPathComponent()  // Tests
    .deletingLastPathComponent()
    .appendingPathComponent("Fixtures/screens")

private let log = ArtifactId(rawValue: "a-000000000001")

@MainActor private func frame(_ name: String) throws -> ShellFrame {
    try Fixture(contentsOf: screens.appendingPathComponent(name + ".json")).pictureFrame()
}

@MainActor private func keptPage(_ loader: ReadLoader) async throws -> ShownArtifact {
    let open = OpenArtifact(log, loader: loader)
    await open.follow()
    guard case .shown(let shown) = open.state else { throw CocoaError(.fileReadCorruptFile) }
    return shown
}

/// The color in the middle of a picture.
private func middle(of picture: NSImage) throws -> NSColor {
    let data = try #require(picture.tiffRepresentation)
    let drawn = try #require(NSBitmapImageRep(data: data))
    let color = try #require(drawn.colorAt(x: drawn.pixelsWide / 2, y: drawn.pixelsHigh / 2))
    return try #require(color.usingColorSpace(.sRGB))
}

@MainActor @Suite(.serialized) struct KeptPageViewTests {
    @Test(.timeLimit(.minutes(2))) func theJobsPageHoldsThePageWithItsRows() async throws {
        let shown = window(of: ShellWindow.picture(of: try frame("Job.keeps")))
        defer { shown.close() }
        #expect(
            try await comesTrue {
                shown.contentView?.layoutSubtreeIfNeeded()
                let words = await asked(
                    artifactPage(in: shown.contentView), "return document.body.innerText")
                return words?.contains("Rowing") == true
            })
    }

    @Test(.timeLimit(.minutes(1))) func aPicturesOwnCodeRunsAndDrawsTheRows() async throws {
        let loader = try frame("Artifacts").source.loader
        let shown = try await keptPage(loader)
        let page =
            "<body style='margin:0'><script>lamplighter.rows('Training').then(rows => {"
            + "document.body.style.background = rows.length ? '#00aa55' : '#fff' })</script>"
        let picture = try #require(
            await PagePictures().picture(
                ofRunning: page, shown, .inList(.page), mark: "", loader: loader))
        let color = try middle(of: picture)
        #expect(color.greenComponent > 0.55 && color.redComponent < 0.3)
    }

    @Test(.timeLimit(.minutes(1))) func aPageThatNeverEndsHasNoPictureAndHoldsNobodyUp()
        async throws
    {
        let loader = try frame("Artifacts").source.loader
        let shown = try await keptPage(loader)
        let pictures = PagePictures(timeLimits: [.seconds(2)])
        let endless = await pictures.picture(
            ofRunning: "<body><script>for (;;) {}</script>", shown, .inList(.page), mark: "",
            loader: loader)
        #expect(endless == nil)
        #expect(await pictures.picture(of: "<p>Rent or buy", .inList(.document)) != nil)
    }
}
