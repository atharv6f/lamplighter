// The wheel behind the trial app's window for the scrolling measurement,
// started by `--turn-wheel`: sixty times a second it turns a mouse wheel one
// notch toward the top of the tallest scrolling view in the window, the long
// chat. The app turns its own wheel because a test runner may not post
// events to the window server on a Mac that has not let it, and then no
// wheel turns at all and nothing says so.

import AppKit
import SwiftUI

/// Turns the wheel over the window it is drawn in.
struct WheelTurner: NSViewRepresentable {
    func makeNSView(context: Context) -> WheelTurnerView {
        WheelTurnerView()
    }

    func updateNSView(_ view: WheelTurnerView, context: Context) {}
}

/// The view whose timer turns the wheel.
final class WheelTurnerView: NSView {
    /// One notch of the wheel, in points, toward the top.
    private let notch: Int32 = 120
    /// A chat this tall is the long one: the side menu's list never is.
    private let longChat: CGFloat = 2_000
    private var turner: Timer?
    private var ticks = 0
    private weak var chat: NSScrollView?

    override func viewDidMoveToWindow() {
        super.viewDidMoveToWindow()
        guard window != nil, turner == nil else { return }
        // The common modes include the one a scroll is tracked in, when the
        // default mode's timers wait.
        let turner = Timer(timeInterval: 1.0 / 60, repeats: true) { [weak self] _ in
            MainActor.assumeIsolated { self?.turn() }
        }
        RunLoop.main.add(turner, forMode: .common)
        self.turner = turner
    }

    /// One notch, handed to the scrolling view as the window would hand it
    /// a mouse's. An event made here comes as the wheel turns it, whatever
    /// way the Mac's own scrolling is set.
    private func turn() {
        guard let scroller = longChatScroller(),
            let made = CGEvent(
                scrollWheelEvent2Source: nil, units: .pixel, wheelCount: 1, wheel1: notch,
                wheel2: 0, wheel3: 0),
            let event = NSEvent(cgEvent: made)
        else { return }
        if roomAbove(in: scroller) { Self.turnsWithRoom += 1 }
        scroller.scrollWheel(with: event)
    }

    /// Throwaway: how many turns came while the chat had room to scroll up,
    /// so the measuring test can tell a scrolling chat from one at its top.
    /// A view may move its content after the turn, so the room is counted,
    /// not the points moved.
    static var turnsWithRoom = 0

    /// Whether any of the chat is above the window.
    private func roomAbove(in scroller: NSScrollView) -> Bool {
        guard let document = scroller.documentView else { return false }
        let seen = scroller.documentVisibleRect
        let above =
            document.isFlipped
            ? seen.minY - document.bounds.minY : document.bounds.maxY - seen.maxY
        return above > 1
    }

    /// The long chat's scrolling view, once the window shows it. Nothing
    /// turns before then, so the window opens as it would for the owner. It
    /// is looked for once a second until found, and then kept: a walk
    /// through every view on each turn would be measured as the chat's own
    /// slowness.
    private func longChatScroller() -> NSScrollView? {
        if let chat, chat.window != nil { return chat }
        ticks += 1
        guard ticks % 60 == 0, let window, window.isVisible, let content = window.contentView,
            let tallest = tallestScroller(in: content), height(of: tallest) >= longChat
        else { return nil }
        chat = tallest
        return chat
    }

    /// The scrolling view whose content is tallest.
    private func tallestScroller(in view: NSView) -> NSScrollView? {
        let here = (view as? NSScrollView).map { [$0] } ?? []
        let below = view.subviews.compactMap { tallestScroller(in: $0) }
        return (here + below).max { height(of: $0) < height(of: $1) }
    }

    private func height(of scroller: NSScrollView) -> CGFloat {
        scroller.documentView?.frame.height ?? 0
    }
}
