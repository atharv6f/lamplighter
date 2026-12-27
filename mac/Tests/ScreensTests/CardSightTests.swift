// Whether all of a card can be seen: a page that scrolls and the window's own
// edge both cut a card off.

import AppKit
import SwiftUI
import Testing

@testable import Screens

/// Whether a card this tall can be seen whole in a window 300 points tall.
@MainActor private func isWhole(_ height: CGFloat, scrolls: Bool) -> Bool {
    let sight = CardSight()
    let card = Color.clear.frame(width: 200, height: height).seen(by: sight)
    let page = VStack {
        if scrolls { ScrollView { card } } else { card.fixedSize() }
    }
    .frame(width: 300, height: 300, alignment: .top)
    let window = NSWindow(
        contentRect: NSRect(x: 0, y: 0, width: 300, height: 300), styleMask: [.titled],
        backing: .buffered, defer: false)
    window.isReleasedWhenClosed = false
    window.contentView = NSHostingView(rootView: page)
    window.contentView?.layoutSubtreeIfNeeded()
    defer { window.close() }
    return sight.isWhole
}

@MainActor @Test func aCardIsInSightOnlyWhole() {
    #expect(isWhole(100, scrolls: true))
    #expect(!isWhole(800, scrolls: true), "The page scrolls")
    #expect(isWhole(100, scrolls: false))
    #expect(!isWhole(800, scrolls: false), "The window's edge cuts it off")
    #expect(!CardSight().isWhole, "In no window")
}
