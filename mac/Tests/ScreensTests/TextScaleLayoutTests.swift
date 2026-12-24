// A selectable text whose size changes while it is on screen, as the View
// menu's Bigger changes it, takes the room the bigger text needs: as wide
// and as tall as the same text drawn at that size from the start.

import AppKit
import Design
import SwiftUI
import Testing

@testable import Screens

/// A reply's words in a column as wide as a chat's, at a text size.
private struct ReplyAtScale: View {
    let scale: CGFloat

    var body: some View {
        SelectableText(shown: ShownText([.shown("Made-up words of a short reply.")], role: .lead))
            .environment(\.textScale, scale)
            .frame(width: 600, alignment: .leading)
    }
}

/// The frame the text view is given, once the host has laid it out.
@MainActor private func textFrame(in host: NSView) throws -> CGRect {
    host.layoutSubtreeIfNeeded()
    let text = try #require(selectableText(in: host))
    return text.frame
}

@MainActor private func selectableText(in view: NSView) -> SelectableTextView? {
    if let found = view as? SelectableTextView { return found }
    return view.subviews.lazy.compactMap { selectableText(in: $0) }.first
}

@MainActor @Test func aTextMadeBiggerOnScreenTakesTheRoomOfOneDrawnBigger() throws {
    let host = NSHostingView(rootView: ReplyAtScale(scale: 1))
    host.frame = CGRect(x: 0, y: 0, width: 600, height: 400)
    let before = try textFrame(in: host)

    host.rootView = ReplyAtScale(scale: 1.2)
    let made = try textFrame(in: host)

    let drawn = NSHostingView(rootView: ReplyAtScale(scale: 1.2))
    drawn.frame = host.frame
    let fresh = try textFrame(in: drawn)
    #expect(fresh.width > before.width * 1.1, "The bigger text is wider")
    #expect(made.size == fresh.size)
}
