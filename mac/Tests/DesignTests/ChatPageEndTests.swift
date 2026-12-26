// The end of a chat stays in view until the owner scrolls away from it: when
// a line comes under the composer, when rows come in one after another, and
// when the owner sends a message, wherever the page was scrolled to. After a
// scroll up, a round arrow goes back to it.

import AppKit
import SwiftUI
import Testing

@testable import Design

/// A made-up chat, taller than its window unless it is given fewer rows.
@MainActor @Observable private final class MadeUpChat {
    /// The number of its oldest row. An older page makes it smaller.
    var oldest = 0
    var rows = 40
    var sent = 0
    var lineUnderComposer = false
    var follows = true
}

private struct MadeUpPage: View {
    let chat: MadeUpChat

    var body: some View {
        ChatPage(
            rows: (chat.oldest..<chat.rows).map {
                TalkRow(id: "\($0)", view: Text(verbatim: "Made-up row \($0)"))
            },
            toEnd: chat.sent, follows: chat.follows, toEndWords: "Jump to latest"
        ) {
            Text(verbatim: "Made-up chat")
        } controls: {
            EmptyView()
        } composer: {
            Color.clear.frame(height: chat.lineUnderComposer ? 120 : 80)
        }
    }
}

/// The page in a window that is never shown, which lays it out as a shown
/// one does.
@MainActor private struct PageInAWindow {
    let chat = MadeUpChat()
    let window: NSWindow

    init() {
        diagnoseTheEnd()
        window = NSWindow(
            contentRect: CGRect(x: 0, y: 0, width: 800, height: 600), styleMask: [.borderless],
            backing: .buffered, defer: false)
        window.isReleasedWhenClosed = false
        window.contentView = NSHostingView(rootView: MadeUpPage(chat: chat))
    }

    /// How far the talk's end is below what shows of it.
    func below() throws -> CGFloat {
        let talk = try talk()
        let height = try #require(talk.documentView).frame.height
        return height - talk.documentVisibleRect.maxY
    }

    /// Scrolls the talk by `points` toward its top, or toward its end for
    /// less than nothing, as the owner's wheel does: the page tells the
    /// owner's own scroll from one its code makes, and any move it did not
    /// make is the owner's. The talk guesses the height of a row it has not
    /// drawn yet and measures it as it comes into view, holding the row at
    /// the top of the window in place, so a move falls short when the rows
    /// it brings in are shorter than their guess. It moves again, as a
    /// wheel's next steps do, until the end has moved by `points` or the
    /// talk goes no farther.
    func scroll(towardTheTopBy points: CGFloat) async throws {
        let wanted = try below() + points
        for _ in 0..<10 {
            let before = try below()
            guard abs(wanted - before) > 1 else { return }
            try moveTheWindow(by: wanted - before)
            try await settle()
            if try abs(below() - before) < 1 { return }
        }
    }

    /// Moves the talk's window as AppKit moves it for a wheel. A made-up
    /// wheel event is not used, since AppKit answers one over a table by
    /// stopping the main run loop, which ends the test run there.
    private func moveTheWindow(by points: CGFloat) throws {
        let talk = try talk()
        let clip = talk.contentView
        let wanted = NSRect(
            origin: NSPoint(x: clip.bounds.minX, y: clip.bounds.minY - points),
            size: clip.bounds.size)
        clip.scroll(to: clip.constrainBoundsRect(wanted).origin)
        talk.reflectScrolledClipView(clip)
    }

    /// Clicks where the round arrow stands when there is one: just under the
    /// talk, in its middle. A click reaches a button only in a window that is
    /// shown, so it is shown far off every screen, and only for the click.
    func clickUnderTheTalk() async throws {
        window.setFrameOrigin(CGPoint(x: -5000, y: -5000))
        window.orderFrontRegardless()
        defer { window.orderOut(nil) }
        try await settle()
        let talk = try talk()
        let seen = talk.convert(talk.bounds, to: nil)
        let place = CGPoint(
            x: seen.midX, y: seen.minY - Space.parts + Space.inControl + ToEndButton.side / 2)
        // Nothing waits between the two: tests take turns, and while one
        // window is held down, macOS 27 gives no other window's button its
        // press.
        for kind in [NSEvent.EventType.leftMouseDown, .leftMouseUp] {
            let event = try #require(
                NSEvent.mouseEvent(
                    with: kind, location: place, modifierFlags: [],
                    timestamp: ProcessInfo.processInfo.systemUptime,
                    windowNumber: window.windowNumber, context: nil, eventNumber: 0,
                    clickCount: 1, pressure: kind == .leftMouseDown ? 1 : 0))
            window.sendEvent(event)
        }
        try await settle()
    }

    /// Lets the page draw what changed. Each change takes a few turns of
    /// the main loop: the new rows, their heights as their views give them,
    /// then the scroll to the end.
    func settle() async throws {
        for _ in 0..<35 {
            window.contentView?.layoutSubtreeIfNeeded()
            try await Task.sleep(for: .milliseconds(20))
        }
    }

    private func talk() throws -> NSScrollView {
        func scrollViews(in view: NSView) -> [NSScrollView] {
            ((view as? NSScrollView).map { [$0] } ?? []) + view.subviews.flatMap(scrollViews)
        }
        return try #require(window.contentView.map(scrollViews)?.first)
    }
}

@MainActor @Test func theEndStaysInViewWhenALineComesUnderTheComposer() async throws {
    let page = PageInAWindow()
    try await page.settle()
    #expect(try abs(page.below()) <= 1)
    page.chat.lineUnderComposer = true
    try await page.settle()
    #expect(try abs(page.below()) <= 1)
    // A row that comes in afterwards is followed as before.
    page.chat.rows += 1
    try await page.settle()
    #expect(try abs(page.below()) <= 1)
}

@MainActor @Test func aSentMessageIsBroughtIntoViewFromAnywhere() async throws {
    let page = PageInAWindow()
    try await page.settle()
    try await page.scroll(towardTheTopBy: 500)
    #expect(try page.below() > 400)
    page.chat.rows += 1
    page.chat.sent += 1
    try await page.settle()
    #expect(try abs(page.below()) <= 1)
    // Its answer is followed as it comes in.
    for _ in 0..<3 {
        page.chat.rows += 1
        try await page.settle()
        #expect(try abs(page.below()) <= 1)
    }
}

@MainActor @Test func aRowThatComesInLeavesAPageScrolledUpWhereItIs() async throws {
    let page = PageInAWindow()
    try await page.settle()
    try await page.scroll(towardTheTopBy: 500)
    let before = try page.below()
    page.chat.rows += 1
    try await page.settle()
    #expect(try page.below() > before)
}

@MainActor @Test func theRoundArrowGoesBackToTheEndAndThePageFollowsAgain() async throws {
    let page = PageInAWindow()
    try await page.settle()
    try await page.scroll(towardTheTopBy: 500)
    page.chat.rows += 1
    try await page.settle()
    #expect(try page.below() > 400)
    try await page.clickUnderTheTalk()
    #expect(try abs(page.below()) <= 1)
    page.chat.rows += 1
    try await page.settle()
    #expect(try abs(page.below()) <= 1)
}

/// The arrow is not there after a slip of the hand, nor on a page that shows
/// a part of the talk, where a click in its place does nothing.
@MainActor @Test(arguments: [(20, true), (500, false)])
func noRoundArrowStandsWhereItIsNotNeeded(scrolledUp: CGFloat, follows: Bool) async throws {
    let page = PageInAWindow()
    try await page.settle()
    page.chat.follows = follows
    try await page.scroll(towardTheTopBy: scrolledUp)
    let before = try page.below()
    #expect(before > 10)
    try await page.clickUnderTheTalk()
    #expect(try abs(page.below() - before) <= 1)
}

@MainActor @Test func thePageFollowsAgainOnceTheOwnerIsBackAtTheEnd() async throws {
    let page = PageInAWindow()
    try await page.settle()
    try await page.scroll(towardTheTopBy: 500)
    let before = try page.below()
    // A shorter window hides more of the talk and moves none of it.
    page.chat.lineUnderComposer = true
    try await page.settle()
    #expect(try abs(page.below() - before - 40) <= 1)
    try await page.scroll(towardTheTopBy: -1_000)
    #expect(try abs(page.below()) <= 1)
    page.chat.rows += 1
    page.chat.lineUnderComposer = false
    try await page.settle()
    page.chat.lineUnderComposer = true
    try await page.settle()
    #expect(try abs(page.below()) <= 1)
}

/// Rows that come in while the ones before them are still moving, in a chat
/// that outgrows its window on the way and in one that is taller from the
/// start.
@MainActor @Test(arguments: [3, 40], [false, true])
func theEndStaysInViewWhileRowsComeInOneAfterAnother(
    rows: Int, lineMoves: Bool
) async throws {
    let page = PageInAWindow()
    page.chat.rows = rows
    try await page.settle()
    let move = Animation.easeOut(duration: 0.2)
    withAnimation(lineMoves ? move : nil) { page.chat.lineUnderComposer = true }
    try await page.settle()
    for _ in 0..<14 {
        withAnimation(move) { page.chat.rows += 1 }
        try await Task.sleep(for: .milliseconds(60))
    }
    try await page.settle()
    #expect(try page.below() <= 1)
}

@MainActor @Test func aPageThatMayNotFollowStaysUntilItMay() async throws {
    let page = PageInAWindow()
    try await page.settle()
    page.chat.follows = false
    page.chat.lineUnderComposer = true
    try await page.settle()
    #expect(try abs(page.below() - 40) <= 1)
    page.chat.follows = true
    try await page.settle()
    #expect(try abs(page.below()) <= 1)
}

@MainActor @Test func olderRowsLeaveAShortChatAtItsEnd() async throws {
    let page = PageInAWindow()
    page.chat.rows = 3
    try await page.settle()
    page.chat.oldest = -40
    try await page.settle()
    #expect(try abs(page.below()) <= 1)
}

/// Throwaway: says how the test process ends, with the stack that ends it.
private let watchTheEnd: Void = {
    atexit {
        FileHandle.standardError.write(
            ("EXIT CALLED\n" + Thread.callStackSymbols.joined(separator: "\n") + "\n").data(
                using: .utf8)!)
    }
    for caught in [SIGSEGV, SIGBUS, SIGILL, SIGTRAP, SIGABRT, SIGTERM, SIGPIPE, SIGHUP] {
        signal(caught) { number in
            FileHandle.standardError.write(
                ("SIGNAL \(number)\n" + Thread.callStackSymbols.joined(separator: "\n") + "\n")
                    .data(using: .utf8)!)
            exit(100 + number)
        }
    }
}()

private func diagnoseTheEnd() {
    _ = watchTheEnd
}
