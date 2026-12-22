// The end of a chat stays in view: when a line comes under the composer, and
// when the owner sends a message, wherever the page was scrolled to.

import AppKit
import SwiftUI
import Testing

@testable import Design

/// A made-up chat, taller than its window.
@MainActor @Observable private final class MadeUpChat {
    var rows = 40
    var sent = 0
    var lineUnderComposer = false
}

private struct MadeUpPage: View {
    let chat: MadeUpChat

    var body: some View {
        ScrollViewReader { proxy in
            ChatPage(scroll: proxy, sent: chat.sent) {
                Text(verbatim: "Made-up chat")
            } controls: {
                EmptyView()
            } talk: {
                ForEach(0..<chat.rows, id: \.self) { Text(verbatim: "Made-up row \($0)") }
            } composer: {
                Color.clear.frame(height: chat.lineUnderComposer ? 120 : 80)
            }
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

    func scrollUp(by points: CGFloat) throws {
        let talk = try talk()
        var origin = talk.contentView.bounds.origin
        origin.y -= points
        talk.contentView.scroll(to: origin)
        talk.reflectScrolledClipView(talk.contentView)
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
    try page.scrollUp(by: 500)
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
    try page.scrollUp(by: 500)
    try await page.settle()
    let before = try page.below()
    page.chat.rows += 1
    try await page.settle()
    #expect(try page.below() > before)
}
