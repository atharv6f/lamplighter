// What stays of a copy or a drag out of a page. Each test has a clipboard of
// its own, never the Mac's.

import AppKit
import Testing

@testable import Screens

@MainActor struct CopiedFromPageTests {
    private let board = NSPasteboard(name: .init("made-up-\(UUID().uuidString)"))
    private let secret = "https://example.com/?rent=1200"

    /// Fills the board as WebKit does for a page that sets what is copied.
    private func pageCopies(_ words: String?) {
        board.clearContents()
        board.setString("<img src='\(secret)'>Rent", forType: .html)
        if let words { board.setString(words, forType: .string) }
    }

    /// Whether the address is in any form on the board.
    private var holdsTheAddress: Bool {
        (board.types ?? []).contains { type in
            guard let data = board.data(forType: type) else { return false }
            return String(decoding: data, as: UTF8.self).contains("example.com")
        }
    }

    @Test func onlyTheWordsStayOfWhatAPageSets() {
        defer { board.releaseGlobally() }
        pageCopies("Rent")
        #expect(holdsTheAddress)
        CopiedFromPage.cleanIfFromPage(board)
        #expect(!holdsTheAddress)
        #expect(board.string(forType: .html) == nil)
        #expect(board.string(forType: .string) == "Rent")
    }

    @Test func theLookOfTheWordsStaysWithoutTheirLinks() throws {
        defer { board.releaseGlobally() }
        let text = NSMutableAttributedString(
            string: "Rent", attributes: [.font: NSFont.boldSystemFont(ofSize: 13)])
        text.addAttribute(.link, value: secret, range: NSRange(location: 0, length: 4))
        pageCopies("Rent")
        board.setData(
            try #require(text.rtf(from: NSRange(location: 0, length: 4))), forType: .rtf)
        CopiedFromPage.cleanIfFromPage(board)
        #expect(!holdsTheAddress)
        let kept = try #require(
            NSAttributedString(
                rtf: try #require(board.data(forType: .rtf)), documentAttributes: nil))
        #expect(kept.string == "Rent")
        let font = kept.attribute(.font, at: 0, effectiveRange: nil) as? NSFont
        #expect(font?.fontDescriptor.symbolicTraits.contains(.bold) == true)
    }

    @Test func whatNoPageGaveIsLeftAlone() {
        defer { board.releaseGlobally() }
        board.clearContents()
        board.setString(secret, forType: .string)
        let before = board.changeCount
        CopiedFromPage.cleanIfFromPage(board)
        #expect(board.changeCount == before)
        #expect(board.string(forType: .string) == secret)
    }

    @Test(.timeLimit(.minutes(1))) func aCopyIsCleanedSoonAfterItIsMade() async throws {
        defer { board.releaseGlobally() }
        let watch = CopyWatch(board, isInFront: { true })
        watch.start()
        defer { watch.stop() }
        pageCopies("Rent")
        for _ in 0..<100 where holdsTheAddress { try await Task.sleep(for: .milliseconds(20)) }
        #expect(!holdsTheAddress)
        #expect(board.string(forType: .string) == "Rent")
    }

    @Test func aCopyJustBeforeThePageIsClosedIsCleaned() {
        defer { board.releaseGlobally() }
        let watch = CopyWatch(board, isInFront: { true })
        watch.start()
        pageCopies("Rent")
        watch.stop()
        #expect(!holdsTheAddress)
    }

    /// That WebKit still starts its drags here is tried by hand.
    @Test func aDragStartsInThePagesOwnMethod() {
        #expect(CleanDrags.isOn)
        #expect(
            WalledWebView.instanceMethod(for: CleanDrags.start)
                != NSView.instanceMethod(for: CleanDrags.start))
    }

    @Test func aCopyMadeInAnotherAppIsLeftAlone() {
        defer { board.releaseGlobally() }
        let watch = CopyWatch(board, isInFront: { false })
        watch.start()
        pageCopies("Rent")
        watch.stop()
        #expect(board.string(forType: .html) != nil)
    }
}
