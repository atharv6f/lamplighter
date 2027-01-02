// The amber dot on the menu bar's lamp: it stands by the roof of the lamp in
// the middle of the button, and takes no click from it.

import AppKit
import Design
import Testing

@testable import Screens

@MainActor @Test func theDotStandsByTheLampsRoof() {
    let button = NSButton(frame: NSRect(x: 0, y: 0, width: 24, height: 22))
    let dot = MenuBarDot()
    dot.stand(on: button)
    button.layoutSubtreeIfNeeded()

    // The lamp's picture is 18 points wide and tall, in the button's middle.
    let lamp = button.bounds.insetBy(dx: 3, dy: 2)
    #expect(lamp.contains(dot.frame))
    #expect(dot.frame.midX > lamp.midX + 5)
    let fromTop = button.isFlipped ? dot.frame.midY : button.bounds.maxY - dot.frame.midY
    #expect(fromTop < 6)
}

@MainActor @Test func aClickOnTheDotIsAClickOnTheLamp() {
    let button = NSButton(frame: NSRect(x: 0, y: 0, width: 24, height: 22))
    let dot = MenuBarDot()
    dot.stand(on: button)
    button.layoutSubtreeIfNeeded()
    #expect(button.hitTest(NSPoint(x: dot.frame.midX, y: dot.frame.midY)) !== dot)
}
