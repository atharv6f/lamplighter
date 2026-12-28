// The box of what a question asks for gives way in a short window, so the
// chat's page never needs more height than its window has, and takes the free
// room over it while the owner writes.

import AppKit
import Design
import SwiftUI
import Testing

@testable import Screens

/// Where the parts of a made-up page were drawn.
@MainActor private final class Drawn {
    var box: CGFloat = 0
    var foot: CGFloat = 0
}

/// A chat's page of a height, with a question whose box holds 500 points and
/// whose other parts take 300, once it is laid out and still.
@MainActor private func drawn(in height: CGFloat, writes: Bool) -> Drawn {
    let drawn = Drawn()
    let page = ChatPage(toEndWords: "Jump to latest") {
        Text(verbatim: "Made-up chat")
    } controls: {
        EmptyView()
    } talk: {
        Text(verbatim: "Made-up reply")
    } above: {
        VStack(spacing: 0) {
            Color.clear.frame(height: 300)
            TallBox(takesFreeRoom: writes) { _, _ in
            } content: {
                Color.clear.frame(height: 500)
            }
            .onGeometryChange(for: CGFloat.self) {
                $0.size.height
            } action: {
                drawn.box = $0
            }
        }
        .environment(\.mostBoxHeight, 220)
        .fixedSize(horizontal: false, vertical: true)
    } composer: {
        Color.clear.frame(height: 80).onGeometryChange(for: CGFloat.self) {
            $0.frame(in: .global).maxY
        } action: {
            drawn.foot = $0
        }
    }
    let host = NSHostingView(rootView: page.frame(width: 800, height: height))
    host.frame = CGRect(x: 0, y: 0, width: 800, height: height)
    // The box settles over a few turns, since it is told of the room once the page
    // is laid out.
    for _ in 0..<20 {
        host.layoutSubtreeIfNeeded()
        RunLoop.main.run(until: Date().addingTimeInterval(0.01))
    }
    return drawn
}

@MainActor @Test func aBoxTakesItsUsualHeightAndMoreWhileTheOwnerWrites() {
    #expect(drawn(in: 1_000, writes: false).box == 220)
    #expect(drawn(in: 1_000, writes: true).box == 360)
}

@MainActor @Test(arguments: [CGFloat(600), 640, 700, 760, 900], [false, true])
func theFootOfThePageStaysInTheWindow(height: CGFloat, writes: Bool) {
    let drawn = drawn(in: height, writes: writes)
    #expect(drawn.box >= 96)
    #expect(drawn.foot > 0)
    #expect(drawn.foot <= height)
}
