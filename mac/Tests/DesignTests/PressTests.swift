// A pressable control answers the pointer: a light shade while it is over
// it, a deeper one while held, none at rest, and a label at half strength
// when it cannot be pressed; and a menu in the window closes
// on a click outside it or on Escape, never on a click inside it or in another
// window. Down and Up move its highlight and Return presses the entry
// highlighted, unless the keyboard is in a field of the menu.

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

@MainActor @Test func escapeClosesAMenuWhereverTheKeyboardIs() {
    let window = NSWindow(
        contentRect: CGRect(x: 0, y: 0, width: 400, height: 400), styleMask: [.titled],
        backing: .buffered, defer: false)
    let composer = PlainTextView(frame: CGRect(x: 0, y: 300, width: 400, height: 60))
    window.contentView?.addSubview(composer)
    window.makeFirstResponder(composer)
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

@Test func theHighlightStartsAtAnEndAndStopsAtEither() {
    #expect(highlightMoved(nil, by: 1, among: 3) == 0)
    #expect(highlightMoved(nil, by: -1, among: 3) == 2)
    #expect(highlightMoved(0, by: 1, among: 3) == 1)
    #expect(highlightMoved(0, by: -1, among: 3) == 0)
    #expect(highlightMoved(2, by: 1, among: 3) == 2)
    #expect(highlightMoved(nil, by: 1, among: 0) == nil)
    // A place past the entries, as when a shorter menu takes the place of
    // a longer one.
    #expect(highlightMoved(5, by: 1, among: 3) == 0)
}

/// A menu in a window, with a message box under it that has the keyboard,
/// and what its keys did.
@MainActor private final class MenuKeys {
    let window = NSWindow(
        contentRect: CGRect(x: 0, y: 0, width: 400, height: 400), styleMask: [.titled],
        backing: .buffered, defer: false)
    let menu = MenuWatchView(frame: CGRect(x: 100, y: 100, width: 200, height: 150))
    let composer = PlainTextView(frame: CGRect(x: 0, y: 300, width: 400, height: 60))
    var moves: [Int] = []
    var presses = 0
    var closes = 0

    init() {
        window.contentView?.addSubview(composer)
        window.contentView?.addSubview(menu)
        window.makeFirstResponder(composer)
        menu.move = { [unowned self] in moves.append($0) }
        menu.press = { [unowned self] in presses += 1 }
        menu.close = { [unowned self] in closes += 1 }
    }

    func takes(_ key: UInt16) -> Bool {
        menu.takes(key, inWindow: window.windowNumber)
    }
}

@MainActor @Test func downUpAndReturnMoveThroughTheMenuNotTheMessageBox() {
    let keys = MenuKeys()
    #expect(keys.takes(MenuWatchView.down))
    #expect(keys.takes(MenuWatchView.up))
    #expect(keys.moves == [1, -1])
    #expect(keys.takes(MenuWatchView.returnKey))
    #expect(keys.takes(MenuWatchView.enter))
    #expect(keys.presses == 2)
    #expect(keys.takes(MenuWatchView.escape))
    #expect(keys.closes == 1)
    // A letter is the message box's.
    #expect(!keys.takes(0))
    #expect(!keys.menu.takes(MenuWatchView.down, inWindow: keys.window.windowNumber + 1))
}

@MainActor @Test func aMenuOverTheMessageBoxTakesItsKeysToo() {
    let keys = MenuKeys()
    keys.composer.frame = CGRect(x: 0, y: 120, width: 400, height: 60)
    #expect(keys.takes(MenuWatchView.down))
    #expect(keys.takes(MenuWatchView.returnKey))
    #expect(keys.moves == [1])
    #expect(keys.presses == 1)
}

@MainActor @Test func aWordBeingComposedKeepsItsKeys() {
    let keys = MenuKeys()
    keys.composer.setMarkedText(
        "k", selectedRange: NSRange(location: 1, length: 0),
        replacementRange: NSRange(location: NSNotFound, length: 0))
    #expect(!keys.takes(MenuWatchView.returnKey))
    #expect(!keys.takes(MenuWatchView.down))
    #expect(keys.presses == 0)
    #expect(keys.moves.isEmpty)
}

@MainActor @Test func returnWithNothingHighlightedIsLeftToTheWindow() {
    let keys = MenuKeys()
    keys.menu.press = nil
    #expect(!keys.takes(MenuWatchView.returnKey))
}

@MainActor @Test func aFieldInTheMenuKeepsItsKeys() {
    let keys = MenuKeys()
    let name = NSTextView(frame: CGRect(x: 110, y: 110, width: 180, height: 24))
    keys.window.contentView?.addSubview(name)
    keys.window.makeFirstResponder(name)
    #expect(!keys.takes(MenuWatchView.down))
    #expect(!keys.takes(MenuWatchView.returnKey))
    #expect(keys.moves.isEmpty)
    #expect(keys.presses == 0)
    // Escape still closes the menu.
    #expect(keys.takes(MenuWatchView.escape))
}

@MainActor @Test func tabAndRightTakeTheRowOfAListOverTheMessageBox() {
    let keys = MenuKeys()
    var taken = 0
    // A menu that a button opened leaves both keys alone.
    #expect(!keys.takes(MenuWatchView.tab))
    keys.menu.take = { taken += 1 }
    keys.composer.string = "@din"
    keys.composer.setSelectedRange(NSRange(location: 4, length: 0))
    #expect(keys.takes(MenuWatchView.tab))
    #expect(keys.takes(MenuWatchView.right))
    #expect(taken == 2)
    // Right goes through what is written, and Tab still takes the row.
    keys.composer.setSelectedRange(NSRange(location: 2, length: 0))
    #expect(!keys.takes(MenuWatchView.right))
    #expect(keys.takes(MenuWatchView.tab))
    #expect(taken == 3)
}

@MainActor @Test func aHeldKeyIsNotForTheList() {
    let keys = MenuKeys()
    var taken = 0
    keys.menu.take = { taken += 1 }
    let window = keys.window.windowNumber
    #expect(!keys.menu.takes(MenuWatchView.tab, with: .shift, inWindow: window))
    #expect(!keys.menu.takes(MenuWatchView.right, with: .command, inWindow: window))
    // The arrow keys always carry these two.
    #expect(keys.menu.takes(MenuWatchView.right, with: [.function, .numericPad], inWindow: window))
    #expect(taken == 1)
}
