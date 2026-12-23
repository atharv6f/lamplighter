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
            contentRect: CGRect(x: -5000, y: -5000, width: 800, height: 600),
            styleMask: [.borderless], backing: .buffered, defer: false)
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
    /// end for less than nothing. The page tells the owner's own scroll from
    /// one that code makes, so the tests scroll as the owner does.
    func turnWheel(by points: Int32) throws {
        let made = try #require(
            CGEvent(
                scrollWheelEvent2Source: nil, units: .pixel, wheelCount: 1, wheel1: points,
                wheel2: 0, wheel3: 0))
        // A wheel event made in code stands where the Mac's pointer is, and a
        // wheel turned outside the talk does not move it.
        let talk = try talk()
        let middle = window.convertPoint(
            toScreen: talk.convert(CGPoint(x: talk.bounds.midX, y: talk.bounds.midY), to: nil))
        let screen = try #require(NSScreen.screens.first).frame
        made.location = CGPoint(x: middle.x, y: screen.height - middle.y)
        try talk.scrollWheel(with: #require(NSEvent(cgEvent: made)))
    }

    /// Clicks where the round arrow stands when there is one: just under the
    /// talk, in its middle. A click reaches a button only in a window
    /// that is shown, so it is shown far off every screen.
    func clickUnderTheTalk() async throws {
        window.orderFrontRegardless()
        defer { window.orderOut(nil) }
        try await settle()
        let talk = try talk()
        let seen = talk.convert(talk.bounds, to: nil)
        let place = CGPoint(
            x: seen.midX, y: seen.minY - Space.parts + Space.inControl + ToEndButton.side / 2)
        for kind in [NSEvent.EventType.leftMouseDown, .leftMouseUp] {
            let event = try #require(
                NSEvent.mouseEvent(
                    with: kind, location: place, modifierFlags: [],
                    timestamp: ProcessInfo.processInfo.systemUptime,
                    windowNumber: window.windowNumber, context: nil, eventNumber: 0,
                    clickCount: 1, pressure: kind == .leftMouseDown ? 1 : 0))
            window.sendEvent(event)
            try await Task.sleep(for: .milliseconds(20))
        }
        try await settle()
    }

    /// Lets the page draw what changed. Each change takes a few turns of
    /// the main loop: the new rows, then the scroll to them.
    func settle() async throws {
        for _ in 0..<20 {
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
