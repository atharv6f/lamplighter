// A pressable control answers the pointer: a light shade while it is over
// it, a deeper one while held, none at rest, and a label at half strength
// when it cannot be pressed; and a menu in the window closes
// on a click outside it or on Escape, never on a click inside it or in another
// window, and has the keyboard while it is open.

import AppKit
import Testing

@testable import Design

@Test func theShadeIsDeeperWhileHeldThanWhileHovered() {
    #expect(PressShade.opacity(hovering: false, held: false) == 0)
    #expect(PressShade.opacity(hovering: true, held: false) == PressShade.hover)
    #expect(PressShade.opacity(hovering: true, held: true) == PressShade.held)
    #expect(PressShade.opacity(hovering: false, held: true) == PressShade.held)
    #expect(PressShade.held > PressShade.hover)
}

@Test func aControlThatCannotBePressedDrawsItsLabelAtHalfStrength() {
    #expect(PressShade.labelOpacity(enabled: true) == 1)
    #expect(PressShade.labelOpacity(enabled: false) == 0.5)
}

@MainActor @Test func aMenuClosesOnAClickOutsideItInItsOwnWindowOnly() {
    let window = NSWindow(
        contentRect: CGRect(x: 0, y: 0, width: 400, height: 400), styleMask: [.titled],
        backing: .buffered, defer: false)
    let menu = MenuWatchView(frame: CGRect(x: 100, y: 100, width: 80, height: 60))
    window.contentView?.addSubview(menu)
    let number = window.windowNumber
    #expect(menu.isOutside(NSPoint(x: 20, y: 20), inWindow: number))
    #expect(!menu.isOutside(NSPoint(x: 120, y: 130), inWindow: number))
    #expect(!menu.isOutside(NSPoint(x: 20, y: 20), inWindow: number + 1))
}

/// A window with the composer's field and another field, and the place where a
/// menu opens.
@MainActor private func composerWindow() -> (NSWindow, PlainTextView, NSTextField) {
    let window = NSWindow(
        contentRect: CGRect(x: 0, y: 0, width: 400, height: 400), styleMask: [.titled],
        backing: .buffered, defer: false)
    let composer = PlainTextView(frame: CGRect(x: 0, y: 300, width: 400, height: 60))
    let other = NSTextField(frame: CGRect(x: 0, y: 20, width: 80, height: 20))
    window.contentView?.addSubview(composer)
    window.contentView?.addSubview(other)
    window.makeFirstResponder(composer)
    return (window, composer, other)
}

/// What stands behind a menu to hold the keyboard while it is open.
@MainActor private func openMenu(in window: NSWindow) -> KeyboardFromComposerView {
    let menu = KeyboardFromComposerView(frame: CGRect(x: 100, y: 100, width: 200, height: 150))
    window.contentView?.addSubview(menu)
    return menu
}

@MainActor @Test func escapeClosesAMenuWhereverTheKeyboardIs() {
    let (window, composer, _) = composerWindow()
    let menu = MenuWatchView(frame: CGRect(x: 100, y: 100, width: 200, height: 150))
    window.contentView?.addSubview(menu)
    let number = window.windowNumber
    #expect(menu.isEscape(MenuWatchView.escape, inWindow: number))
    #expect(!menu.isEscape(MenuWatchView.escape, inWindow: number + 1))
    #expect(!menu.isEscape(0, inWindow: number))
    composer.setMarkedText(
        "k", selectedRange: NSRange(location: 1, length: 0),
        replacementRange: NSRange(location: NSNotFound, length: 0))
    #expect(!menu.isEscape(MenuWatchView.escape, inWindow: number))
}

@MainActor @Test func aMenuHasTheKeyboardUntilItCloses() async throws {
    let (window, composer, _) = composerWindow()
    let menu = openMenu(in: window)
    #expect(window.firstResponder !== composer)
    menu.removeFromSuperview()
    // What SwiftUI does once a view that had the focus is gone.
    window.makeFirstResponder(nil)
    try await Task.sleep(for: .milliseconds(50))
    #expect(window.firstResponder === composer)
}

@MainActor @Test func aFieldTheMenuOpenedKeepsTheKeyboard() async throws {
    let (window, composer, other) = composerWindow()
    let menu = openMenu(in: window)
    window.makeFirstResponder(other)
    menu.removeFromSuperview()
    try await Task.sleep(for: .milliseconds(50))
    #expect(window.firstResponder !== composer)
    #expect(other.currentEditor() != nil)
}
