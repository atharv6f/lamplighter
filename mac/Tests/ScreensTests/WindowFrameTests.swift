// The main window's size and place are kept between runs: a window kept
// under a name saves its frame there, and the next window kept under that
// name opens at it.

import AppKit
import Testing

@testable import Screens

/// A name no other test or run of the app uses, taken out of the defaults
/// once the test ends.
private let madeUpName = "Made-up window kept by a test"

@MainActor private func window() -> NSWindow {
    let window = NSWindow(
        contentRect: NSRect(x: 40, y: 40, width: 300, height: 200),
        styleMask: [.titled, .resizable], backing: .buffered, defer: true)
    window.isReleasedWhenClosed = false
    return window
}

@MainActor private func forgetTheSavedFrame() {
    NSWindow.removeFrame(usingName: madeUpName)
}

@MainActor @Test func aKeptWindowOpensAtTheFrameTheLastOneHad() {
    forgetTheSavedFrame()
    defer { forgetTheSavedFrame() }
    let first = window()
    keepFrame(of: first, as: madeUpName)
    // Inside the main screen's visible area. On a Mac with two screens the
    // frame at a fixed place came back moved, which fits that place lying
    // on the screen the Mac did not save the frame against.
    let screen = NSScreen.main?.visibleFrame ?? .zero
    let moved = NSRect(x: screen.minX + 120, y: screen.minY + 90, width: 640, height: 420)
    first.setFrame(moved, display: false)
    // The first run ends.
    first.setFrameAutosaveName("")
    first.close()
    let next = window()
    keepFrame(of: next, as: madeUpName)
    #expect(next.frame == moved)
    #expect(next.frameAutosaveName == madeUpName)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aViewKeepsTheFrameOfTheWindowItIsPutIn() async {
    forgetTheSavedFrame()
    defer { forgetTheSavedFrame() }
    let shown = window()
    let keeper = FrameKeepingView()
    keeper.name = madeUpName
    shown.contentView?.addSubview(keeper)
    while shown.frameAutosaveName != madeUpName, !Task.isCancelled {
        await Task.yield()
    }
    #expect(shown.frameAutosaveName == madeUpName)
    shown.setFrameAutosaveName("")
}
