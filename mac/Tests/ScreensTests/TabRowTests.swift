// Which press of a tab renames it. The double click itself is made in the screen
// tests, since only a running app has clicks that macOS counted.

import AppKit
import Testing

@testable import Screens

@MainActor private func click(_ count: Int) throws -> NSEvent {
    try #require(
        NSEvent.mouseEvent(
            with: .leftMouseUp, location: .zero, modifierFlags: [], timestamp: 0,
            windowNumber: 0, context: nil, eventNumber: 0, clickCount: count, pressure: 0))
}

@MainActor @Test func onlyTheSecondClickOfADoubleClickRenamesATab() throws {
    #expect(try !isDoubleClick(click(1)))
    #expect(try isDoubleClick(click(2)))
}

/// Space and VoiceOver press a tab too, with no click to count.
@MainActor @Test func aPressWithoutAClickOnlyShowsATab() throws {
    let space = try #require(
        NSEvent.keyEvent(
            with: .keyDown, location: .zero, modifierFlags: [], timestamp: 0, windowNumber: 0,
            context: nil, characters: " ", charactersIgnoringModifiers: " ", isARepeat: false,
            keyCode: 49))
    #expect(!isDoubleClick(space))
    #expect(!isDoubleClick(nil))
}
