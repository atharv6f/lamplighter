// What stays of a copy or a drag out of a page. Each test has a clipboard of
// its own, never the Mac's.

import AppKit
import Testing
import WebKit

@testable import Screens

@MainActor struct CopiedFromPageTests {
    private let board = NSPasteboard(name: .init("made-up-\(UUID().uuidString)"))
    private let secret = "https://example.com/?rent=1200"

    @MainActor private final class App { var isInFront = false }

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
        CopiedFromPage.clean(board)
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
        board.setData(text.rtf(from: NSRange(location: 0, length: 4)), forType: .rtf)
        CopiedFromPage.clean(board)
        #expect(!holdsTheAddress)
        let rtf = try #require(board.data(forType: .rtf))
        let kept = try #require(NSAttributedString(rtf: rtf, documentAttributes: nil))
        #expect(kept.string == "Rent")
        let font = kept.attribute(.font, at: 0, effectiveRange: nil) as? NSFont
        #expect(font?.fontDescriptor.symbolicTraits.contains(.bold) == true)
    }

    @Test func whatNoPageGaveIsLeftAlone() {
        defer { board.releaseGlobally() }
        let watch = CopyWatch(board, isInFront: { true })
        watch.start()
        defer { watch.stop() }
        board.clearContents()
        board.setString(secret, forType: .string)
        let before = board.changeCount
        watch.look()
        #expect(board.changeCount == before)
        #expect(board.string(forType: .string) == secret)
    }

    /// WebKit names every form first and fills them one by one.
    @Test func aCopyIsCleanedOnlyOnceItIsWritten() {
        defer { board.releaseGlobally() }
        let watch = CopyWatch(board, isInFront: { true })
        watch.start()
        defer { watch.stop() }
        board.declareTypes([.html, .string, CopiedFromPage.webKit], owner: nil)
        watch.look()
        board.setString("<img src='\(secret)'>Rent", forType: .html)
        watch.look()
        board.setString("Rent", forType: .string)
        board.setData(Data("null:made-up".utf8), forType: CopiedFromPage.webKit)
        watch.look()
        #expect(!holdsTheAddress)
        #expect(board.string(forType: .string) == "Rent")
    }

    @Test func aFormFilledAfterTheCleaningIsCleanedToo() {
        defer { board.releaseGlobally() }
        let watch = CopyWatch(board, isInFront: { true })
        watch.start()
        pageCopies("Rent")
        for _ in 0...20 { watch.look() }
        #expect(!holdsTheAddress)
        board.setString("<img src='\(secret)'>Rent", forType: .html)
        watch.stop()
        #expect(!holdsTheAddress)
        #expect(board.string(forType: .string) == "Rent")
    }

    @Test(.timeLimit(.minutes(1))) func aCopyIsCleanedSoonAfterItIsMade() async throws {
        defer { board.releaseGlobally() }
        let watch = CopyWatch(board, isInFront: { true })
        watch.start()
        defer { watch.stop() }
        pageCopies("Rent")
        for _ in 0..<500 where holdsTheAddress { try await Task.sleep(for: .milliseconds(20)) }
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

    /// The page here was slow, and the owner is in another app by now.
    @Test func aPagesCopyIsCleanedAlsoBehindAnotherApp() {
        defer { board.releaseGlobally() }
        let watch = CopyWatch(board, isInFront: { false })
        watch.start()
        pageCopies("Rent")
        board.setData(Data("null:made-up".utf8), forType: CopiedFromPage.webKit)
        watch.stop()
        #expect(!holdsTheAddress)
        #expect(board.string(forType: .string) == "Rent")
    }

    /// The owner copies in a browser and comes back to the app.
    @Test func aCopyMadeInAnotherAppIsLeftAlone() {
        defer { board.releaseGlobally() }
        let app = App()
        // Its own, or every other test running beside it would hear that the
        // app comes to the front.
        let news = NotificationCenter()
        let watch = CopyWatch(board, news: news, isInFront: { app.isInFront })
        watch.start()
        pageCopies("Rent")
        board.setData(Data("https://example.com".utf8), forType: CopiedFromPage.webKit)
        news.post(name: NSApplication.willBecomeActiveNotification, object: nil)
        app.isInFront = true
        watch.stop()
        #expect(board.string(forType: .html) != nil)
    }

    @Test func aPageIsWatchedWhileItIsOnTheScreen() async throws {
        let page = WalledPage()
        await page.show("<p>Rent")
        let view = try #require(page.view)
        #expect(!view.copyWatch.isRunning)
        let window = NSWindow(
            contentRect: NSRect(x: -9000, y: -9000, width: 40, height: 30),
            styleMask: [.borderless], backing: .buffered, defer: false)
        window.isReleasedWhenClosed = false
        window.contentView = view
        #expect(view.copyWatch.isRunning)
        window.contentView = nil
        #expect(!view.copyWatch.isRunning)
        window.close()
    }

    @Test func aDraggedLinkLeavesTheWordsItShows() {
        defer { board.releaseGlobally() }
        for (shown, left) in [("Rent", "Rent"), (secret, nil), ("example.com", nil)] {
            board.clearContents()
            board.setString(secret, forType: .URL)
            board.setString(secret, forType: .string)
            board.setString(shown, forType: CopiedFromPage.linkWords)
            CopiedFromPage.cleanDrag(board)
            #expect(!holdsTheAddress)
            #expect(board.string(forType: .string) == left)
            #expect(board.pasteboardItems?.count == 1)
        }
    }

    /// Asks the page's view for a drag as WebKit does, with a stand-in for
    /// AppKit's side. That WebKit still asks this way is tried by hand.
    @Test func aDragIsCleanedBeforeItStarts() throws {
        defer { board.releaseGlobally() }
        #expect(CleanDrags.isOn)
        let appKits = try #require(class_getInstanceMethod(NSView.self, CleanDrags.start))
        var types: [NSPasteboard.PasteboardType]?
        let record:
            @convention(block) (
                NSView, NSImage, NSPoint, NSSize, NSEvent, NSPasteboard, NSObject, Bool
            ) -> Void = { _, _, _, _, _, board, _, _ in types = board.types }
        let real = method_setImplementation(appKits, imp_implementationWithBlock(record))
        defer { method_setImplementation(appKits, real) }

        // A page that lets something be dragged and sets only HTML for it.
        pageCopies(nil)
        let view = WalledWebView(frame: .zero, configuration: WKWebViewConfiguration())
        let press = try #require(
            NSEvent.mouseEvent(
                with: .leftMouseDown, location: .zero, modifierFlags: [], timestamp: 0,
                windowNumber: 0, context: nil, eventNumber: 0, clickCount: 1, pressure: 1))
        typealias Drag =
            @convention(c) (
                NSObject, Selector, NSImage, NSPoint, NSSize, NSEvent, NSPasteboard, NSObject, Bool
            ) -> Void
        unsafeBitCast(try #require(view.method(for: CleanDrags.start)), to: Drag.self)(
            view, CleanDrags.start, NSImage(), .zero, .zero, press, board, view, true)
        #expect(!holdsTheAddress)
        // macOS lists the empty form under a second name of its own.
        board.clearContents()
        board.setString("", forType: CopiedFromPage.nothing)
        #expect(types == board.types)
    }
}
