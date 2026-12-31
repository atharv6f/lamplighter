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

/// A chat's page with a question whose box holds 500 points and whose other
/// parts take 300.
@MainActor private func page(writes: Bool, into drawn: Drawn) -> some View {
    ChatPage(toEndWords: "Jump to latest") {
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
}

/// Lays a view out until it is still. The box settles over a few turns, since it
/// is told of the room once the page is laid out.
@MainActor private func settle(_ view: NSView) {
    for _ in 0..<20 {
        view.layoutSubtreeIfNeeded()
        RunLoop.main.run(until: Date().addingTimeInterval(0.01))
    }
}

/// The made-up page at a height.
@MainActor private func drawn(in height: CGFloat, writes: Bool) -> Drawn {
    let drawn = Drawn()
    let host = NSHostingView(
        rootView: page(writes: writes, into: drawn).frame(width: 800, height: height))
    host.frame = CGRect(x: 0, y: 0, width: 800, height: height)
    settle(host)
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

/// The window is never shown. It lays its page out as a shown one does, and grows
/// when the page asks for more height than it has.
@MainActor @Test(arguments: [false, true])
func aWindowMadeSmallerWhileAQuestionIsOpenStaysSmall(writes: Bool) throws {
    let drawn = Drawn()
    let window = NSWindow(
        contentRect: CGRect(x: 0, y: 0, width: 800, height: 900), styleMask: [.borderless],
        backing: .buffered, defer: false)
    window.isReleasedWhenClosed = false
    let host = NSHostingView(rootView: page(writes: writes, into: drawn))
    window.contentView = host
    settle(host)
    // What the page makes its window's least height. A card that asks for all
    // its room keeps a shown window tall.
    #expect(window.contentMinSize.height <= 640)
    // Shorter than this, the window would cut the question's answers.
    #expect(window.contentMinSize.height > 500)
    let tall = drawn.box
    for height in [CGFloat(760), 700, 640] {
        window.setContentSize(CGSize(width: 800, height: height))
        settle(host)
        #expect(host.frame.height == height)
        #expect(drawn.foot <= height)
    }
    #expect(drawn.box < tall)
    window.setContentSize(CGSize(width: 800, height: 900))
    settle(host)
    #expect(drawn.box == tall)
}

@MainActor @Test func aChatThatAsksNothingFitsAShortWindow() {
    let quiet = ChatPage(toEndWords: "Jump to latest") {
        Text(verbatim: "Made-up chat")
    } controls: {
        EmptyView()
    } talk: {
        ForEach(0..<40, id: \.self) { Text(verbatim: "Made-up row \($0)") }
    } composer: {
        Color.clear.frame(height: 80)
    }
    let host = NSHostingController(rootView: quiet)
    #expect(host.sizeThatFits(in: CGSize(width: 800, height: 300)).height <= 300)
}
