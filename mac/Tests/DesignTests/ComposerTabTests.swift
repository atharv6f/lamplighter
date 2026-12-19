// Tab leaves the composer for the next control and types nothing, as Tab
// leaves any field; Shift-Tab goes back to the control before it.

import AppKit
import Testing

@testable import Design

@MainActor private func composerBetween() -> (NSWindow, NSTextField, PlainTextView, NSTextField) {
    let window = NSWindow(
        contentRect: CGRect(x: 0, y: 0, width: 400, height: 300), styleMask: [.titled],
        backing: .buffered, defer: false)
    let before = NSTextField(frame: CGRect(x: 10, y: 10, width: 100, height: 22))
    let composer = PlainTextView(frame: CGRect(x: 10, y: 50, width: 300, height: 40))
    let after = NSTextField(frame: CGRect(x: 10, y: 100, width: 100, height: 22))
    for view in [before, composer, after] { window.contentView?.addSubview(view) }
    before.nextKeyView = composer
    composer.nextKeyView = after
    window.makeFirstResponder(composer)
    return (window, before, composer, after)
}

/// The control the keyboard is in: a one-line field's own editor stands for
/// the field.
@MainActor private func holdingTheKeyboard(_ window: NSWindow) -> NSResponder? {
    guard let editor = window.firstResponder as? NSText, editor.isFieldEditor else {
        return window.firstResponder
    }
    return editor.delegate as? NSResponder
}

@MainActor @Test func tabLeavesTheComposerForTheNextControlAndTypesNothing() {
    let (window, _, composer, after) = composerBetween()
    composer.insertTab(nil)
    #expect(holdingTheKeyboard(window) === after)
    #expect(composer.string.isEmpty)
}

@MainActor @Test func shiftTabGoesBackToTheControlBefore() {
    let (window, before, composer, _) = composerBetween()
    composer.insertBacktab(nil)
    #expect(holdingTheKeyboard(window) === before)
    #expect(composer.string.isEmpty)
}
