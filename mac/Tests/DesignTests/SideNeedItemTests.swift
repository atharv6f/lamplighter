// A row of what needs the owner, while the pointer is on it: the dots of its
// menu lie over none of its words.

import AppKit
import SwiftUI
import Testing

@testable import Design

/// How wide a row's two texts were drawn.
@MainActor private final class Drawn {
    var name: CGFloat = 0
    var need: CGFloat = 0
}

@MainActor private func widths(showingDots: Bool) -> Drawn {
    let drawn = Drawn()
    let row = SideNeedItem(icon: .talk, isHere: false) {
    } name: {
        Text(verbatim: "A made-up chat with a name too long for the side menu")
            .onGeometryChange(for: CGFloat.self) {
                $0.size.width
            } action: {
                drawn.name = $0
            }
    } need: {
        Color.clear.frame(height: 20)
            .onGeometryChange(for: CGFloat.self) {
                $0.size.width
            } action: {
                drawn.need = $0
            }
    }
    let host = NSHostingView(
        rootView: row.environment(\.rowShowsDots, showingDots).frame(width: 256, height: 60))
    host.frame = CGRect(x: 0, y: 0, width: 256, height: 60)
    host.layoutSubtreeIfNeeded()
    return drawn
}

@MainActor @Test func theNameMakesRoomForTheDotsAndTheNeedKeepsItsOwn() {
    let (before, after) = (widths(showingDots: false), widths(showingDots: true))
    #expect(after.need == before.need)
    // A cut text ends with its last whole letter, so it can be narrower still.
    #expect(after.name <= before.need - rowDots)
    #expect(before.name > before.need - rowDots)
}
