// The side menu in a short window: the list keeps room for its first rows,
// however little height the window offers and however long the list is.

import AppKit
import SwiftUI
import Testing

@testable import Design

@MainActor @Test func theListsKeepTheirRoomInAShortWindow() {
    let menu = SideMenu {
        EmptyView()
    } places: {
        EmptyView()
    } tabs: {
        EmptyView()
    } list: {
        // Chats taller than any short window.
        Color.clear.frame(height: 600)
    } foot: {
        EmptyView()
    }
    let host = NSHostingController(rootView: menu.frame(width: 280))
    // Asked for no height at all, the menu gives its least.
    let least = host.sizeThatFits(in: CGSize(width: 280, height: 0)).height
    #expect(least >= sideMenuListLeastHeight)
}

@MainActor @Test func aLongListDoesNotMakeTheLeastWindowTaller() {
    func least(list: CGFloat) -> CGFloat {
        let menu = SideMenu {
            EmptyView()
        } places: {
            EmptyView()
        } tabs: {
            EmptyView()
        } list: {
            Color.clear.frame(height: list)
        } foot: {
            EmptyView()
        }
        let host = NSHostingController(rootView: menu.frame(width: 280))
        return host.sizeThatFits(in: CGSize(width: 280, height: 0)).height
    }
    #expect(least(list: 900) == least(list: 40))
}

/// How far the menu's chats are scrolled from their top.
@MainActor private func chatsScrolled(in view: NSView) -> CGFloat? {
    if let scroller = view as? NSScrollView { return scroller.contentView.bounds.origin.y }
    for subview in view.subviews {
        if let scrolled = chatsScrolled(in: subview) { return scrolled }
    }
    return nil
}

/// How far a menu of forty chat rows, in a window that shows about ten,
/// scrolls its chats with the row given as shown, looked at until it moves
/// or for five seconds.
@MainActor private func scrolled(showing shown: Int?) async throws -> CGFloat {
    let menu = SideMenu(shown: shown.map { AnyHashable($0) }) {
        EmptyView()
    } places: {
        EmptyView()
    } tabs: {
        EmptyView()
    } list: {
        ForEach(0..<40, id: \.self) { row in
            Text(verbatim: "Chat \(row)").frame(height: 30).id(AnyHashable(row))
        }
    } foot: {
        EmptyView()
    }
    let window = NSWindow(
        contentRect: NSRect(x: 0, y: 0, width: 280, height: 400), styleMask: [.titled],
        backing: .buffered, defer: false)
    let host = NSHostingView(rootView: menu.frame(width: 280, height: 400))
    window.contentView = host
    // The scroll comes once the rows are laid out in the window.
    var scrolled: CGFloat = 0
    var looks = 0
    while scrolled == 0 && looks < 100 {
        window.layoutIfNeeded()
        try await Task.sleep(for: .milliseconds(50))
        scrolled = try #require(chatsScrolled(in: host))
        looks += 1
    }
    return scrolled
}

@MainActor @Test(.timeLimit(.minutes(1))) func theOpenChatsRowIsScrolledIntoSight() async throws {
    #expect(try await scrolled(showing: 35) != 0)
}

@MainActor @Test(.timeLimit(.minutes(1))) func withNoOpenChatTheChatsStayAtTheirTop() async throws {
    #expect(try await scrolled(showing: nil) == 0)
}

/// How narrow the settings' menu can be at a text size. The main menu has the
/// same frame.
@MainActor private func leastWidth(atTextScale scale: CGFloat) -> CGFloat {
    let menu = SettingsMenu {
        EmptyView()
    } pages: {
        EmptyView()
    }
    let host = NSHostingController(rootView: menu.environment(\.textScale, scale))
    return host.sizeThatFits(in: CGSize(width: 0, height: 400)).width
}

@MainActor @Test func theMenuGivesWayLessWithBiggerText() {
    #expect(leastWidth(atTextScale: 0.9) == 240)
    #expect(leastWidth(atTextScale: 1) == 240)
    #expect(leastWidth(atTextScale: 1.1) > 240)
    #expect(leastWidth(atTextScale: 1.5) == 280)
}
