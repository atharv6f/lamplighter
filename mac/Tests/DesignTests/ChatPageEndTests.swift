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
        ScrollViewReader { proxy in
            ChatPage(
                scroll: proxy, toEnd: chat.sent, follows: chat.follows,
                toEndWords: "Jump to latest"
            ) {
                Text(verbatim: "Made-up chat")
            } controls: {
                EmptyView()
            } talk: {
                ForEach(chat.oldest..<chat.rows, id: \.self) { Text(verbatim: "Made-up row \($0)") }
            } composer: {
                Color.clear.frame(height: chat.lineUnderComposer ? 120 : 80)
            }
            // As the chat's own page does when an older page comes in.
            .onChange(of: chat.oldest) { before, _ in proxy.scrollTo(before, anchor: .top) }
        }
    }
}

/// The page in a window that is never shown, which lays it out as a shown
/// one does.
@MainActor private struct PageInAWindow {
    let chat = MadeUpChat()
    let window: NSWindow

    init() {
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

    /// Turns a mouse's wheel over the talk, toward its top, or toward its
    /// end for less than nothing, and comes back once the talk has moved.
    /// The page tells the owner's own scroll from one that code makes, so
    /// the tests scroll as the owner does.
    ///
    /// The page takes a turn of the wheel at once and moves on a later turn
    /// of the main loop. The move was lost when the main thread was held for
    /// long in between, as another test may hold it. So the main loop turns
    /// in here, where no other test gets the main thread.
    ///
    /// macOS itself also loses a turn, or takes it late, when the main thread
    /// is held, over a plain list too. So every half second what is still
    /// missing is turned again, or turned back.
    func turnWheel(by points: Int32) throws {
        let talk = try talk()
        let before = try below()
        // The talk stops at its top and at its end, so it may move by less
        // than asked, or stand there already and not move.
        let after = min(max(before + CGFloat(points), 0), before + talk.documentVisibleRect.minY)
        try talk.scrollWheel(with: aTurn(by: points))
        let latest = Date.now.addingTimeInterval(5)
        var again = Date.now.addingTimeInterval(0.5)
        while try abs(below() - after) > 1, Date.now < latest {
            if Date.now > again {
                try talk.scrollWheel(with: aTurn(by: Int32((after - below()).rounded())))
                again = Date.now.addingTimeInterval(0.5)
            }
            RunLoop.main.run(mode: .default, before: .now.addingTimeInterval(0.01))
        }
        let now = try below()
        try #require(
            abs(now - after) <= 1,
            "5 s after the wheel turned by \(points), \(now) is below the talk, not \(after).")
    }

    /// One made-up turn of a mouse's wheel.
    private func aTurn(by points: Int32) throws -> NSEvent {
        let made = try #require(
            CGEvent(
                scrollWheelEvent2Source: nil, units: .pixel, wheelCount: 1, wheel1: points,
                wheel2: 0, wheel3: 0))
        return try #require(NSEvent(cgEvent: made))
    }

    /// Clicks where the round arrow stands when there is one: just under the
    /// talk, in its middle. A click reaches a button only in a window that is
    /// shown, so it is shown far off every screen. It goes there only now,
    /// since a made-up wheel moves nothing in a window that far off.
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
    /// the main loop: the new rows, then the scroll to them. The page looks
    /// at its end once more 400 ms after a change, and this waits until that
    /// is over: a test that went on at the same moment lost its scroll to it.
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
    try page.turnWheel(by: 500)
    try await page.settle()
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
    try page.turnWheel(by: 500)
    try await page.settle()
    let before = try page.below()
    page.chat.rows += 1
    try await page.settle()
    #expect(try page.below() > before)
}

/// The page is about to go to its end for a new row when the owner turns the
/// wheel. No task runs in between, since nothing waits.
@MainActor @Test func aTurnOfTheWheelIsNotTakenBackByARowThatCameJustBefore() async throws {
    let page = PageInAWindow()
    try await page.settle()
    page.chat.rows += 1
    page.window.contentView?.layoutSubtreeIfNeeded()
    try page.turnWheel(by: 500)
    try await page.settle()
    #expect(try page.below() > 400)
}

@MainActor @Test func theRoundArrowGoesBackToTheEndAndThePageFollowsAgain() async throws {
    let page = PageInAWindow()
    try await page.settle()
    try page.turnWheel(by: 500)
    try await page.settle()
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
func noRoundArrowStandsWhereItIsNotNeeded(scrolledUp: Int32, follows: Bool) async throws {
    let page = PageInAWindow()
    try await page.settle()
    page.chat.follows = follows
    try page.turnWheel(by: scrolledUp)
    try await page.settle()
    let before = try page.below()
    #expect(before > 10)
    try await page.clickUnderTheTalk()
    #expect(try abs(page.below() - before) <= 1)
}

@MainActor @Test func thePageFollowsAgainOnceTheOwnerIsBackAtTheEnd() async throws {
    let page = PageInAWindow()
    try await page.settle()
    try page.turnWheel(by: 500)
    try await page.settle()
    let before = try page.below()
    // A shorter window hides more of the talk and moves none of it.
    page.chat.lineUnderComposer = true
    try await page.settle()
    #expect(try abs(page.below() - before - 40) <= 1)
    try page.turnWheel(by: -1_000)
    try await page.settle()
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
