// The side menu in a short window: the chats keep room for their heading and
// their first rows, however little height the window offers.

import AppKit
import SwiftUI
import Testing

@testable import Design

@MainActor @Test func theChatsKeepTheirRoomInAShortWindow() {
    let menu = SideMenu {
        EmptyView()
    } top: {
        EmptyView()
    } places: {
        EmptyView()
    } chats: {
        // Chats taller than any short window.
        Color.clear.frame(height: 600)
    } foot: {
        EmptyView()
    }
    let host = NSHostingController(rootView: menu.frame(width: 280))
    // Asked for no height at all, the menu gives its least.
    let least = host.sizeThatFits(in: CGSize(width: 280, height: 0)).height
    #expect(least >= sideMenuChatsLeastHeight)
}

/// How far the menu's chats are scrolled from their top.
@MainActor private func chatsScrolled(in view: NSView) -> CGFloat? {
    if let scroller = view as? NSScrollView { return scroller.contentView.bounds.origin.y }
    for subview in view.subviews {
        if let scrolled = chatsScrolled(in: subview) { return scrolled }
    }
    return nil
}

@MainActor @Test(.timeLimit(.minutes(1))) func theOpenChatsRowIsScrolledIntoSight() async throws {
    let menu = SideMenu(shown: AnyHashable(35)) {
        EmptyView()
    } top: {
        EmptyView()
    } places: {
        EmptyView()
    } chats: {
        // Forty rows, far more than the window shows; the open one is near
        // the end.
        ForEach(0..<40, id: \.self) { row in
            Text(verbatim: "Chat \(row)").frame(height: 30).id(AnyHashable(row))
        }
    } foot: {
        EmptyView()
    }
    let window = NSWindow(
        contentRect: NSRect(x: 0, y: 0, width: 280, height: 400), styleMask: [.titled],
        backing: .buffered, defer: false)
    window.contentView = NSHostingView(rootView: menu.frame(width: 280, height: 400))
    // The scroll comes once the rows are laid out in the window.
    var scrolled: CGFloat = 0
    var looks = 0
    while scrolled == 0 && looks < 100 {
        window.layoutIfNeeded()
        try await Task.sleep(for: .milliseconds(50))
        scrolled = try #require(chatsScrolled(in: try #require(window.contentView)))
        looks += 1
    }
    #expect(scrolled != 0)
}
