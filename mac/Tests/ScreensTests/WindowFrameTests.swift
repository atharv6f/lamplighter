// The main window's size and place are kept between runs: a window kept
// under a name saves its frame there, and the next window kept under that
// name opens at it.

import AppKit
import Testing

@testable import Screens

@MainActor private func window() -> NSWindow {
    let window = NSWindow(
        contentRect: NSRect(x: 40, y: 40, width: 300, height: 200),
        styleMask: [.titled, .resizable], backing: .buffered, defer: true)
    window.isReleasedWhenClosed = false
    return window
}

/// Takes a made-up name's frame out of the defaults. Each test has a name of
/// its own: two windows can't be kept under one name at a time, and the test
/// that waits holds its window while the other one runs.
@MainActor private func forgetTheFrame(savedAs madeUpName: String) {
    NSWindow.removeFrame(usingName: madeUpName)
}

@MainActor @Test func aKeptWindowOpensAtTheFrameTheLastOneHad() {
    let madeUpName = "Made-up window opened again by a test"
    forgetTheFrame(savedAs: madeUpName)
    defer { forgetTheFrame(savedAs: madeUpName) }
    let first = window()
    keepFrame(of: first, as: madeUpName)
    let moved = NSRect(x: 120, y: 90, width: 640, height: 420)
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
    let madeUpName = "Made-up window a test puts a view in"
    forgetTheFrame(savedAs: madeUpName)
    defer { forgetTheFrame(savedAs: madeUpName) }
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

@MainActor @Test func theSetUpHasItsOwnSizeAndTheAppsOwnComesBack() {
    let madeUpName = "Made-up window a test sets up"
    forgetTheFrame(savedAs: madeUpName)
    defer { forgetTheFrame(savedAs: madeUpName) }
    let shown = window()
    keepFrame(of: shown, as: madeUpName)
    // Clear of the Dock, since macOS moves a window that comes back out from
    // behind it.
    let own = NSRect(x: 60, y: 200, width: 700, height: 460)
    shown.setFrame(own, display: false)
    showSetUpSize(in: shown)
    #expect(shown.contentLayoutRect.size == CGSize(width: 1000, height: 680))
    // Moving the set-up's window is not kept as the app's own place.
    shown.setFrameOrigin(NSPoint(x: 5, y: 5))
    showAppSize(in: shown, keptAs: madeUpName)
    #expect(shown.frame == own)
    #expect(shown.frameAutosaveName == madeUpName)
    shown.setFrameAutosaveName("")
}
