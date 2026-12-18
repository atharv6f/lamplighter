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
